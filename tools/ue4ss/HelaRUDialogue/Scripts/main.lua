-- HelaRUDialogue: plays Russian voice lines for in-game dialogue boxes.
--
-- The game's dialogue widget (W_DialogueBox) calls "Assign Dialogue"(DialogueAsset, Index)
-- when it shows a line. We play /Game/HelaRU/Dialogue/<DialogueAsset>_<Index> (shipped in
-- zzz_HelaRUDlg_P.utoc) if it exists, and stop it when the next line starts or the box closes.
-- Lines without a voice file are simply silent, as in the original game.

local MOD = "[HelaRUDialogue] "
local BOX = "/Game/SH/UI/Player/W_DialogueBox.W_DialogueBox_C"
local SOUND_DIR = "/Game/HelaRU/Dialogue/"
local DEBOUNCE_MS = 150
local VERBOSE = false  -- set to true to log every dialogue-widget call (diagnostics)

local current = nil    -- UAudioComponent of the line that is playing
local pendingSeq = 0   -- increases with every Assign Dialogue call (debounce)
local hooked = false

local function log(msg) print(MOD .. msg .. "\n") end

local function valid(o) return o ~= nil and o:IsValid() end

local function stopCurrent(reason)
    if valid(current) then
        current:Stop()
        if VERBOSE then log("stop (" .. reason .. ")") end
    end
    current = nil
end

-- Loaders, tried in order. LoadAsset (UE4SS) goes through the asset registry, which
-- doesn't know our added files, so the engine's own soft-path loader is the fallback.
local loaders = {
    {"StaticFindObject", function(path) return StaticFindObject(path) end},
    {"KismetSystemLibrary.LoadAsset_Blocking", function(path)
        local ksl = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
        local soft = ksl:MakeSoftObjectPath(path)
        local ref = ksl:Conv_SoftObjPathToSoftObjRef(soft)
        return ksl:LoadAsset_Blocking(ref)
    end},
    {"LoadAsset", function(path) return LoadAsset(path) end},
}
local workingLoader = nil  -- name of the loader that succeeded in the self-test

local function findSound(name, verbose)
    local path = SOUND_DIR .. name .. "." .. name
    for _, l in ipairs(loaders) do
        if workingLoader == nil or l[1] == "StaticFindObject" or l[1] == workingLoader then
            local ok, res = pcall(l[2], path)
            if verbose then
                log(string.format("  loader %s: ok=%s valid=%s %s", l[1], tostring(ok),
                    tostring(ok and valid(res)), ok and "" or tostring(res)))
            end
            if ok and valid(res) then return res, l[1] end
        end
    end
    return nil
end

local function selfTest()
    log("self-test: loading DDA_StartFamiliarize_0")
    local snd, how = findSound("DDA_StartFamiliarize_0", true)
    if snd then
        workingLoader = how
        log("self-test OK via " .. how .. ": " .. snd:GetFullName())
    else
        log("self-test FAILED: voice files cannot be loaded")
    end
end

local function playLine(widget, assetName, index)
    local name = assetName .. "_" .. tostring(index)
    local snd = findSound(name)
    stopCurrent("next line")
    if not snd then
        if VERBOSE then log("no voice for " .. name) end
        return
    end
    local gs = StaticFindObject("/Script/Engine.Default__GameplayStatics")
    if not valid(gs) or not valid(widget) then return end
    current = gs:SpawnSound2D(widget, snd, 1.0, 1.0, 0.0, nil, false, true)
    log("play " .. name)
end

local function hookAll()
    if hooked then return end
    hooked = true

    RegisterHook(BOX .. ":Assign Dialogue", function(self, asset, index)
        local widget = self:get()
        local dda = asset:get()
        local idx = index:get()
        if not valid(dda) then return end
        local assetName = dda:GetFName():ToString()
        if VERBOSE then log("Assign Dialogue " .. assetName .. " #" .. tostring(idx)) end
        pendingSeq = pendingSeq + 1
        local mySeq = pendingSeq
        ExecuteWithDelay(DEBOUNCE_MS, function()
            if mySeq ~= pendingSeq then return end   -- a newer line arrived meanwhile
            ExecuteInGameThread(function() playLine(widget, assetName, idx) end)
        end)
    end)

    local function stopOn(fn)
        RegisterHook(BOX .. ":" .. fn, function()
            if VERBOSE then log(fn) end
            pendingSeq = pendingSeq + 1
            stopCurrent(fn)
        end)
    end
    stopOn("Send Dialogue Finished Event And Reset")
    stopOn("BP_OnDeactivated")

    if VERBOSE then
        for _, fn in ipairs({"Start Dialogue", "Pop Dialogue", "Jump to Index", "IterateDialogueBlock",
                             "Add Block to Box", "Add All Dialogues To Box", "Time Out Dialogue",
                             "Play Dialogue Sound", "Wrap Up Comment"}) do
            pcall(RegisterHook, BOX .. ":" .. fn, function() log("call " .. fn) end)
        end
    end
    log("hooks registered")
    selfTest()
end

-- The widget blueprint is loaded on demand; register hooks as soon as its class exists.
local function tryHook()
    if hooked then return true end
    local cls = StaticFindObject(BOX)
    if valid(cls) then
        local ok, err = pcall(hookAll)
        if not ok then log("hook error: " .. tostring(err)); hooked = false end
        return true
    end
    return false
end

LoopAsync(2000, function()
    ExecuteInGameThread(function() tryHook() end)
    return hooked  -- returning true stops the loop
end)

log("loaded, waiting for " .. BOX)
