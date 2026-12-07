// Decode a cooked Unreal Engine 5 RADA SoundWave (.uexp + .ubulk) to a 16-bit WAV.
//
// Usage: rada_to_wav <asset.uexp> <asset.ubulk> <out.wav>
//
// Layout of the cooked data (UE 5.6, streamed SoundWave):
//   .uexp  : ... RadAFileHeader (tag "RADA", stored as "ADAR" bytes) + stream headers ...
//   .ubulk : streamed chunks 1..N concatenated; each chunk may start with an
//            FStreamedAudioChunkSeekTable ("SEEK" magic) that must be skipped.
// Audio blocks never span chunk boundaries, so we skip SEEK tables wherever they
// appear at a block boundary and feed everything else to the decoder.
//
// Links against Epic's radaudio_decoder_win64.lib shipped with UE 5.6.

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>

#include "rada_decode.h"

static std::vector<uint8_t> ReadFile(const char* path)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) { std::fprintf(stderr, "cannot open %s\n", path); std::exit(1); }
    return std::vector<uint8_t>(std::istreambuf_iterator<char>(f), {});
}

template <typename T> static T Rd(const uint8_t* p) { T v; std::memcpy(&v, p, sizeof(T)); return v; }

// Returns the size of a SEEK table at p (0 if none / invalid).
static size_t SeekTableSize(const uint8_t* p, size_t avail)
{
    if (avail < 9 || std::memcmp(p, "SEEK", 4) != 0) return 0;
    uint8_t mode = p[4];
    size_t off = 5;
    auto u16array = [&](void) -> bool {
        if (off + 4 > avail) return false;
        int32_t n = Rd<int32_t>(p + off);
        if (n < 0 || off + 4 + size_t(n) * 2 > avail) return false;
        off += 4 + size_t(n) * 2;
        return true;
    };
    if (mode == 0) {            // ConstantSamplesPerEntry: u16 frames/entry, u32 start, TArray<u16>
        off += 2 + 4;
        if (!u16array()) return 0;
    } else if (mode == 1) {     // VariableSamplesPerEntry: TArray<u16> offsets, u32 first time, TArray<u16> times
        if (!u16array()) return 0;
        off += 4;
        if (!u16array()) return 0;
    } else {
        return 0;
    }
    return off;
}

static void WriteWav(const char* path, const std::vector<int16_t>& pcm, uint32_t rate, uint16_t ch)
{
    std::ofstream f(path, std::ios::binary);
    uint32_t data = uint32_t(pcm.size() * 2), riff = 36 + data, fmt = 16, byteRate = rate * ch * 2;
    uint16_t pcmTag = 1, align = ch * 2, bits = 16;
    f.write("RIFF", 4); f.write((char*)&riff, 4); f.write("WAVE", 4);
    f.write("fmt ", 4); f.write((char*)&fmt, 4); f.write((char*)&pcmTag, 2); f.write((char*)&ch, 2);
    f.write((char*)&rate, 4); f.write((char*)&byteRate, 4); f.write((char*)&align, 2); f.write((char*)&bits, 2);
    f.write("data", 4); f.write((char*)&data, 4); f.write((const char*)pcm.data(), data);
}

int main(int argc, char** argv)
{
    if (argc != 4) { std::fprintf(stderr, "usage: rada_to_wav <uexp> <ubulk> <out.wav>\n"); return 2; }
    std::vector<uint8_t> uexp = ReadFile(argv[1]);
    std::vector<uint8_t> bulk = ReadFile(argv[2]);

    // Locate the RADA header in the .uexp.
    size_t hdrPos = SIZE_MAX;
    for (size_t i = 0; i + 4 <= uexp.size(); ++i)
        if (std::memcmp(&uexp[i], "ADAR", 4) == 0) { hdrPos = i; break; }
    if (hdrPos == SIZE_MAX) { std::fprintf(stderr, "no RADA header in uexp\n"); return 1; }

    const RadAFileHeader* fh = RadAGetFileHeader(&uexp[hdrPos], uexp.size() - hdrPos);
    if (!fh) { std::fprintf(stderr, "invalid RADA header\n"); return 1; }
    uint32_t bytesToOpen = RadAGetBytesToOpen(fh);
    if (hdrPos + bytesToOpen > uexp.size()) { std::fprintf(stderr, "header truncated\n"); return 1; }
    const uint32_t rate = RadASampleRateFromEnum(fh->sample_rate);
    const uint32_t channels = fh->channels;
    std::printf("RADA v%u, %u ch, %u Hz, %llu frames (%.2f s), seek entries %u, header %u bytes\n",
                fh->version, channels, rate, (unsigned long long)fh->frame_count,
                rate ? double(fh->frame_count) / rate : 0.0, fh->seek_table_entry_count, bytesToOpen);

    // Open the decoder from the header bytes.
    uint32_t memNeeded = 0;
    if (RadAGetMemoryNeededToOpen(&uexp[hdrPos], bytesToOpen, &memNeeded) != 0) {
        std::fprintf(stderr, "RadAGetMemoryNeededToOpen failed\n"); return 1;
    }
    std::vector<uint8_t> containerMem(memNeeded, 0);
    RadAContainer* container = reinterpret_cast<RadAContainer*>(containerMem.data());
    if (!RadAOpenDecoder(&uexp[hdrPos], bytesToOpen, container, memNeeded)) {
        std::fprintf(stderr, "RadAOpenDecoder failed\n"); return 1;
    }

    std::vector<float> deint(size_t(RadADecodeBlock_MaxOutputFrames) * channels);
    std::vector<int16_t> pcm;
    pcm.reserve(size_t(fh->frame_count) * channels);
    std::vector<const float*> srcs(channels);

    // The decoder must see each streamed chunk on its own (like UE does): the last
    // block of a chunk only validates when the buffer ends exactly at the chunk end.
    auto nextChunkStart = [&](size_t from) -> size_t {
        for (size_t i = from; i + 4 <= bulk.size(); ++i)
            if (bulk[i] == 'S' && std::memcmp(&bulk[i], "SEEK", 4) == 0 && SeekTableSize(&bulk[i], bulk.size() - i))
                return i;
        return bulk.size();
    };

    size_t pos = 0, seekTables = 0, blocks = 0;
    size_t chunkEnd = bulk.size();
    while (pos < bulk.size()) {
        if (size_t st = SeekTableSize(&bulk[pos], bulk.size() - pos)) {
            pos += st; ++seekTables;
            chunkEnd = nextChunkStart(pos);
            continue;
        }
        if (pos >= chunkEnd) { chunkEnd = nextChunkStart(pos); continue; }
        uint32_t need = 0;
        RadAExamineBlockResult r = RadAExamineBlock(container, &bulk[pos], chunkEnd - pos, &need);
        if (r != RadAExamineBlockResult::Valid) {
            // trailing padding is fine; anything else is reported
            bool allZero = true;
            for (size_t i = pos; i < bulk.size(); ++i) if (bulk[i]) { allZero = false; break; }
            if (!allZero) std::fprintf(stderr, "warning: invalid block at bulk offset %zu (result %d), stopping\n", pos, int(r));
            break;
        }
        size_t consumed = 0;
        int16_t frames = RadADecodeBlock(container, &bulk[pos], need, deint.data(), RadADecodeBlock_MaxOutputFrames, &consumed);
        if (frames == RadADecodeBlock_Error) { std::fprintf(stderr, "decode error at %zu\n", pos); return 1; }
        if (frames == RadADecodeBlock_Done) break;
        pos += consumed; ++blocks;
        if (frames > 0) {
            for (uint32_t c = 0; c < channels; ++c) srcs[c] = deint.data() + size_t(RadADecodeBlock_MaxOutputFrames) * c;
            size_t at = pcm.size();
            pcm.resize(at + size_t(frames) * channels);
            RadAInterleave(&pcm[at], srcs.data(), channels, uint32_t(frames));
        }
    }
    if (pcm.size() > size_t(fh->frame_count) * channels) pcm.resize(size_t(fh->frame_count) * channels);

    WriteWav(argv[3], pcm, rate, uint16_t(channels));
    std::printf("decoded %zu blocks, skipped %zu SEEK tables, wrote %zu frames (%.2f s) -> %s\n",
                blocks, seekTables, pcm.size() / channels, double(pcm.size() / channels) / rate, argv[3]);
    return 0;
}
