// LEGO Star Wars: The Video Game, for every version runners use: the retail PC game (patch 2), the
// Japanese PC game, and the GameCube game in Dolphin. Podrace runs the last two.
// By Elle and Joeyfordayz, with the New Game start by coolestto.
//
// The versions share their level numbers, door names and cutscene list, so they all use the same
// rules. Only the addresses differ. https://github.com/ellierocks/autosplitters has the evidence for
// them, and the same splitter for LiveSplit One.

state("LegoStarwars") {}
state("podrace-emu") {}
state("podrace-dolphin") {}
state("Dolphin") {}
state("DolphinQt2") {}
state("DolphinWx") {}
state("DolphinNoGUI") {}

startup {
    refreshRate = 60;

    settings.Add("start_options", true, "Start the timer");
    settings.Add("newgame", true, "When New Game is chosen", "start_options");
    settings.SetToolTip("newgame", "For full runs: Any%, All Minikits, 100% and NG+. Loading a save doesn't start it.");
    settings.Add("freeplay", false, "When a level is entered from the Diner", "start_options");
    settings.SetToolTip("freeplay", "For Free Play and single levels. Starts as the picture wipes to the level.");
    settings.Add("rushstart", false, "When the podrace countdown ends", "start_options");
    settings.SetToolTip("rushstart", "For Minikit Rush and True Jedi Rush. Starts on Go.");

    settings.Add("split_options", true, "Split (the end of every chapter always does)");
    settings.Add("room", false, "On every room of the Any% route", "split_options");
    settings.SetToolTip("room", "Each room splits once per visit to its chapter. Laps 2 and 3 of the podrace count as rooms.");
    settings.Add("ruinwarp", false, "On the Ruin wrong warps to the endings (NG+)", "split_options");
    settings.SetToolTip("ruinwarp", "The wrong warps from Ruin of the Jedi to the Episode I and II endings.");

    settings.Add("end_options", true, "Split on the final hit, not after the cutscene that follows it");
    settings.Add("maul", true, "Darth Maul (Any%)", "end_options");
    settings.SetToolTip("maul", "Tick the chapter your run ends on. A chapter still splits only once.");
    settings.Add("vader", false, "Darth Vader (All Minikits)", "end_options");
    settings.Add("anh", false, "A New Hope (All Levels, 100%)", "end_options");
    settings.Add("rushend", false, "Gunship Cavalry (Minikit Rush, True Jedi Rush)", "end_options");

    settings.Add("reset_options", true, "Reset the timer");
    settings.Add("resetonmenu", true, "When returning to the title screen", "reset_options");
    settings.Add("ngplus", false, "Only when New Game is chosen (NG+)", "reset_options");
    settings.SetToolTip("ngplus", "For NG+, which goes through the title screen during the run. The title screen then doesn't reset; choosing New Game does, and starts the next run.");

    // Where each version keeps what the rules read.
    // level: the loaded level, then the requested one. scene: whether a cutscene is playing, then a
    // pointer to it. cutscenes: the list of all cutscenes. podrace: points to the podrace's state,
    // which has the seconds before the start at countdown. levels: the level table.
    vars.GameCube = new Dictionary<string, uint> {
        { "level", 0x804093AC }, { "saveslot", 0x80408234 }, { "door", 0x801DC964 },
        { "scene", 0x8040AFAC }, { "cutscenes", 0x801DF4E0 },
        { "podrace", 0x80409C94 }, { "countdown", 0xB000 }, { "levels", 0x801D68EC },
    };
    vars.Patch2 = new Dictionary<string, uint> {
        { "level", 0x771444 }, { "saveslot", 0x77C244 }, { "door", 0x79B0E0 },
        { "scene", 0x32DCA68 }, { "cutscenes", 0x7687A0 },
        { "podrace", 0x79C50C }, { "countdown", 0xAF80 }, { "levels", 0x76C0E8 },
    };
    vars.Japanese = new Dictionary<string, uint> {
        { "level", 0x772434 }, { "saveslot", 0x77BE74 }, { "door", 0x7993A0 },
        { "scene", 0x32A02E8 }, { "cutscenes", 0x7697A0 },
        { "podrace", 0x79A7C8 }, { "countdown", 0xAF80 }, { "levels", 0x76D0D8 },
    };

    // Dolphin has the GameCube's memory as a 32 MiB mapping, with the disc's magic at 0x1C.
    vars.IsMem1 = (Func<Process, IntPtr, bool>)((process, mem1) => {
        var magic = process.ReadBytes(mem1 + 0x1C, 4);
        return magic != null && BitConverter.ToUInt32(magic, 0) == 0x3D9F33C2;
    });
    vars.FindMem1 = (Func<Process, IntPtr>)(process => {
        foreach (var page in process.MemoryPages(true))
            if (page.Type == MemPageType.MEM_MAPPED && (long)page.RegionSize == 0x2000000
                && vars.IsMem1(process, page.BaseAddress))
                return page.BaseAddress;
        return IntPtr.Zero;
    });

    // Whether this PC version is the one running: its level table has the Diner's path.
    vars.IsVersion = (Func<Process, Dictionary<string, uint>, bool>)((process, version) => {
        var pointer = process.ReadBytes(new IntPtr((long)version["levels"] + 123 * 0xA8 + 8), 4);
        if (pointer == null) return false;
        var path = process.ReadBytes(new IntPtr(BitConverter.ToInt32(pointer, 0)), 10);
        return path != null && Encoding.ASCII.GetString(path) == "Map\\Map_E\0";
    });

    // Story chapters as level-table index ranges (the game's level table), each from its
    // _Intro to its _Status level. Room splits re-arm when the level moves to another chapter.
    var chapters = new int[][] {
        new[] { 0, 6 }, // Negotiations
        new[] { 7, 13 }, // Invasion
        new[] { 14, 22 }, // Escape
        new[] { 23, 32 }, // Podrace
        new[] { 33, 43 }, // Theed
        new[] { 44, 50 }, // Maul
        new[] { 52, 61 }, // Kamino
        new[] { 62, 71 }, // Factory
        new[] { 72, 75 }, // Jedi Battle
        new[] { 76, 78 }, // Gunship
        new[] { 79, 83 }, // Dooku
        new[] { 86, 87 }, // Dogfight
        new[] { 88, 97 }, // Chancellor
        new[] { 98, 99 }, // Grievous
        new[] { 100, 104 }, // Kashyyyk
        new[] { 105, 110 }, // Ruin
        new[] { 111, 115 }, // Vader
        new[] { 119, 122 }, // Bonus
    };
    vars.ChapterOf = (Func<int, int>)(level => {
        foreach (var c in chapters) if (level >= c[0] && level <= c[1]) return c[0];
        return -1;
    });

    // Room splits (Any%), each taken once per chapter visit: the chapter (its first level),
    // then entering ("in") or leaving ("out") a door in that chapter, or a level loading
    // (for rooms reached by more than one door or wrong warp, or with no usable door).
    // Chancellor rooms 3-7, Ruin's Temple_C, Vader_B/C and Maul_E (door_17 or the wrong warp)
    // are levels; door names repeat between levels, so doors only count in their own chapter.
    vars.Rooms = new string[] {
        "0 in door_to_hangar",
        "7 in door_into_ruins1",
        "7 in door_into_ruins2",
        "7 out door_into_ruins2",
        "7 in door_swamp",
        "14 in RescueA_RescueB",
        "14 in RescueB_RescueC",
        "14 in RescueC_RescueE",
        "33 in retakeA_retakeB",
        "33 in retakeB_retakeD",
        "33 in retakeD_retakeE",
        "33 in retakeE_retakeF",
        "33 in Palace_Hangar",
        "52 in door1in",
        "52 in door10out",
        "52 out door10out",
        "52 in door2corr",
        "52 in door_bossout",
        "62 in door_4",
        "62 in door_3in",
        "62 in door_5in",
        "62 in door_6in",
        "62 in door_8out",
        "76 in GunshipA_mid",
        "76 in GunshipA_B",
        "79 in door_main_in",
        "88 in door_grev",
        "88 level 89",
        "88 level 90",
        "88 level 91",
        "88 level 92",
        "88 level 93",
        "100 in door_to_beach",
        "100 in door_to_swamp",
        "100 in door_to_forest",
        "105 in door_to_inside",
        "105 level 109",
        "105 in door_to_control",
        "111 level 113",
        "111 level 114",
        "111 in door_fight",
        "44 in door_2",
        "44 in door_3",
        "44 level 48",
        "44 in door_8",
    };
    // The podrace lap door: its first two crossings split, the third rolls into the outro.
    vars.PodraceLapSplits = 2;

    // A chapter's level ends when the game requests its status level (each chapter's
    // last level above) or an outro level that only leads there. The player loses control then.
    vars.Outros = new HashSet<int> { 5, 12, 21, 30, 31, 42, 59, 60, 74, 82, 95, 96 };
    vars.EndsChapter = (Func<int, bool>)(request => vars.Outros.Contains(request)
        || chapters.Any(c => c[1] == request));

    // The cutscenes that start on the final hit of a run, in the game's list of cutscenes. Darth
    // Vader's is another one if the players are a certain pair of characters.
    vars.FinalHits = new Dictionary<string, int[]> {
        { "maul", new[] { 37 } }, // ep1_darthmaul_outro
        { "vader", new[] { 89, 90 } }, // ep3_darthvader_outro1, ep3_darthvader_outro2
        { "anh", new[] { 95 } }, // ep4_episode_outro
        { "rushend", new[] { 59 } }, // ep2_gunshipcavalry_outro
    };

    // Podrace's co-op rollback puts back RAM from a few frames earlier and plays them again,
    // so reading it can show a change, its undoing and the change again within a fraction of
    // a second. Whether something already had this value within the last second: then it is
    // no change, or only a rollback's. On PC this also hides that the game clears the current
    // cutscene for a moment every frame.
    var lastSeen = new Dictionary<string, long>();
    vars.LastSeen = lastSeen;
    vars.Had = (Func<string, bool>)(value => {
        long now = Stopwatch.GetTimestamp(), last;
        bool had = lastSeen.TryGetValue(value, out last) && now - last <= Stopwatch.Frequency;
        lastSeen[value] = now;
        return had;
    });

    // Ends this chapter, unless it already has in this visit. Its final hit, outro and status
    // screen can all come after each other, and only the first counts.
    vars.End = (Func<int, bool>)(chapter => {
        bool first = chapter != -1 && vars.Ended != chapter;
        vars.Ended = chapter;
        return first;
    });
}

init {
    vars.Version = null;
    vars.Mem1 = IntPtr.Zero;
    vars.NextScan = 0L;
    vars.HasSample = false;
}

update {
    if (vars.Version == null) {
        long now = Stopwatch.GetTimestamp();
        if (now < vars.NextScan) return false;
        vars.NextScan = now + Stopwatch.Frequency;
        if (game.ProcessName.ToLower() == "legostarwars") {
            if (vars.IsVersion(game, vars.Patch2)) vars.Version = vars.Patch2;
            else if (vars.IsVersion(game, vars.Japanese)) vars.Version = vars.Japanese;
        } else {
            vars.Mem1 = vars.FindMem1(game);
            if (vars.Mem1 != IntPtr.Zero) vars.Version = vars.GameCube;
        }
        if (vars.Version == null) return false;
    }

    Dictionary<string, uint> at = vars.Version;
    IntPtr mem1 = vars.Mem1;
    bool gamecube = mem1 != IntPtr.Zero;
    // Takes the game's own addresses. Null if there is nothing there.
    Func<uint, int, byte[]> read = (address, size) => {
        if (!gamecube) return IntPtr.Size == 4 && address >= 0x80000000 ? null : game.ReadBytes(new IntPtr((long)address), size);
        if (address < 0x80000000 || address >= 0x81800000) return null;
        return game.ReadBytes(mem1 + (int)(address - 0x80000000), size);
    };
    // The GameCube's memory is big-endian, the PC's little-endian.
    Func<uint, byte[]> word = address => {
        var bytes = read(address, 4);
        if (bytes != null && gamecube) Array.Reverse(bytes);
        return bytes;
    };

    // The save slot is read after the request, as New Game sets it just after that.
    byte[] level = word(at["level"]), request = word(at["level"] + 4), saveslot = word(at["saveslot"]);
    byte[] sceneplaying = word(at["scene"]), scene = word(at["scene"] + 4), door = read(at["door"], 16);
    if (level == null || request == null || saveslot == null || sceneplaying == null || scene == null
        || door == null) {
        // Emulation stopped: look for the game again.
        if (!gamecube || !vars.IsMem1(game, mem1)) {
            vars.Version = null;
            vars.Mem1 = IntPtr.Zero;
            vars.HasSample = false;
        }
        return false;
    }

    // level: the loaded level, as an index in the level table. request: the level to load next, -1
    // for none, held from the start of the fade out until the picture wipes to the new level.
    current.level = BitConverter.ToInt32(level, 0);
    current.request = BitConverter.ToInt32(request, 0);
    current.saveslot = BitConverter.ToInt32(saveslot, 0);
    // The door the player last came through.
    current.door = Encoding.ASCII.GetString(door).Split('\0')[0];
    // Which cutscene is playing or, on GameCube, started last.
    current.sceneplaying = BitConverter.ToInt32(sceneplaying, 0) != 0;
    current.scene = BitConverter.ToUInt32(scene, 0);
    // Its header, at +8, is an entry of the list of cutscenes. -1 for none.
    current.cutscene = -1;
    var header = current.scene == 0 ? null : word(current.scene + 8);
    if (header != null) {
        long offset = (long)BitConverter.ToUInt32(header, 0) - at["cutscenes"];
        if (offset >= 0 && offset < 96 * 0x40 && offset % 0x40 == 0) current.cutscene = (int)(offset / 0x40);
    }
    // The seconds left before the podrace starts. Only means something on its track.
    current.countdown = 0f;
    var podrace = word(at["podrace"]);
    var countdown = podrace == null ? null : word(BitConverter.ToUInt32(podrace, 0) + at["countdown"]);
    if (countdown != null) current.countdown = BitConverter.ToSingle(countdown, 0);

    // The first sample after attaching or reopening a game has no previous frame.
    if (!vars.HasSample) vars.LastSeen.Clear();
    if (vars.Had("level " + current.level)) old.level = current.level;
    if (vars.Had("request " + current.request)) old.request = current.request;
    if (vars.Had("door " + current.door)) old.door = current.door;
    if (vars.Had("scene " + current.sceneplaying + " " + current.scene)) {
        old.sceneplaying = current.sceneplaying;
        old.scene = current.scene;
    }
    if (!vars.HasSample) {
        vars.HasSample = true;
        vars.Taken = new HashSet<int>();
        vars.Laps = 0;
        vars.Ended = -1;
        vars.Entering = false;
        vars.Counting = false;
        return false;
    }

    int chapter = vars.ChapterOf(current.level);
    if (vars.ChapterOf(old.level) != chapter) {
        vars.Taken.Clear();
        vars.Laps = 0;
        if (vars.Ended != chapter) vars.Ended = -1;
    }

    // The title (124) requests the Diner (123) with no save slot. Loading a save requests it too,
    // but keeps its slot.
    current.newgame = current.level == 124 && old.request != 123 && current.request == 123 && current.saveslot == -1;

    // The picture wipes to a chapter that was entered from the Diner.
    if (old.level != current.level) vars.Entering = old.level == 123 && chapter != -1;
    current.entered = vars.Entering && current.request == -1;
    if (current.entered) vars.Entering = false;

    // The first part of the podrace track (27) sets the countdown to 3 seconds. Until then it means
    // nothing.
    vars.Counting = current.level == 27
        && (vars.Counting || (current.countdown >= 2.5f && current.countdown <= 3f));
    current.racestarted = vars.Counting && current.countdown <= 0f;
    if (current.racestarted) vars.Counting = false;

    // A cutscene started since the last update. Nocuts Noships ends one on its first frame, so it
    // may never be seen playing; the pointer to it still changes.
    current.scenestarted = (current.scene != old.scene && current.scene != 0)
        || (!old.sceneplaying && current.sceneplaying);
}

start {
    return (settings["newgame"] && current.newgame)
        || (settings["freeplay"] && current.entered)
        || (settings["rushstart"] && current.racestarted);
}

split {
    int chapter = vars.ChapterOf(current.level), requested = vars.ChapterOf(current.request);
    if (current.request != old.request && vars.EndsChapter(current.request) && vars.End(requested))
        return true;

    if (settings["room"]) {
        if (chapter == 23 && old.door != current.door && current.door == "door_B") {
            vars.Laps++;
            if (vars.Laps <= vars.PodraceLapSplits) return true;
        }
        string[] rooms = vars.Rooms;
        for (int i = 0; i < rooms.Length; i++) {
            var room = rooms[i].Split(' ');
            int roomChapter = int.Parse(room[0]);
            // The door changes before the next room's level loads; the request covers a door that
            // leads into the chapter.
            bool here = roomChapter == chapter || roomChapter == requested;
            bool reached = room[1] == "level"
                ? current.level == int.Parse(room[2]) && old.level != current.level
                : here && old.door != current.door && (room[1] == "in" ? current.door : old.door) == room[2];
            if (reached && !vars.Taken.Contains(i)) {
                vars.Taken.Add(i);
                return true;
            }
        }
    }

    if (current.scenestarted) {
        foreach (var end in (Dictionary<string, int[]>)vars.FinalHits)
            if (settings[end.Key] && end.Value.Contains((int)current.cutscene) && vars.End(chapter)) return true;
    }

    // The wrong warps to the Episode I and II endings leave Ruin through this door, and the door
    // they go to has no name.
    return settings["ruinwarp"] && old.door == "door_to_archive" && current.door == ""
        && current.request != 123 && current.request != 124;
}

reset {
    // LiveSplit only runs this while the timer is running or paused, so a finished NG+ run needs a
    // manual reset (LiveSplit One restarts it).
    if (settings["ngplus"]) return current.newgame;
    return settings["resetonmenu"] && current.request == 124;
}
