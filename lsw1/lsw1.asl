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
    settings.Add("introtext", false, "When START is pressed on the intro text", "start_options");
    settings.SetToolTip("introtext", "For single levels and Episode RTA.");
    settings.Add("freeplay", false, "When a level is entered from the Diner", "start_options");
    settings.SetToolTip("freeplay", "For full Free Play runs. Starts as the picture wipes to the level.");
    settings.Add("rushstart", false, "When the podrace starts after its intro", "start_options");
    settings.SetToolTip("rushstart", "For Minikit Rush and True Jedi Rush, in Replay Story. Starts as the picture wipes to the track.");

    settings.Add("split_options", true, "Split (every chapter always does, as it goes to its status screen)");
    settings.Add("room", false, "On every room of the Any% route", "split_options");
    settings.SetToolTip("room", "Each room splits once per visit to its chapter. Laps 2 and 3 of the podrace count as rooms.");
    settings.Add("ruinwarp", false, "On the Ruin wrong warps to the endings (NG+)", "split_options");
    settings.SetToolTip("ruinwarp", "The wrong warps from Ruin of the Jedi to the Episode I and II endings.");

    settings.Add("end_options", true, "End the run on");
    settings.Add("maul", true, "Darth Maul's outro (Any%)", "end_options");
    settings.SetToolTip("maul", "Tick what your run ends on. An outro then splits as it starts, when you lose control, and not again at the status screen.");
    settings.Add("dooku", false, "Count Dooku's outro (NoCut + NoShips)", "end_options");
    settings.Add("vader", false, "Darth Vader's outro (All Minikits)", "end_options");
    settings.Add("anh", false, "A New Hope's outro (All Levels, 100% NSR)", "end_options");
    settings.Add("rushend", false, "Gunship Cavalry's outro (Minikit Rush, True Jedi Rush)", "end_options");
    settings.Add("shop", false, "The last purchase in the shop (100%)", "end_options");
    settings.SetToolTip("shop", "Splits when every hint, character and extra that costs studs has been bought.");

    settings.Add("reset_options", true, "Reset the timer");
    settings.Add("resetonmenu", true, "When returning to the title screen", "reset_options");
    settings.Add("ngplus", false, "Only when New Game is chosen (NG+)", "reset_options");
    settings.SetToolTip("ngplus", "For NG+, which goes through the title screen during the run. The title screen then doesn't reset; choosing New Game does, and starts the next run.");

    // Where each version keeps what the rules read.
    // level: the loaded level, then the requested one. scene: whether a cutscene is playing, then a
    // pointer to it. cutscenes: the list of all cutscenes. levels: the level table. introtext: the seconds left
    // of the fade out of a chapter's intro text. It stays at 1 until START is pressed. bought: what has
    // been bought in the shop, one bit for each item: 64 for the hints, 64 for the characters and 16
    // for the extras.
    // The rest tells when a PC game loads. restart: the level is to start over, -1 for no. fade: 1 once the
    // picture has faded out. starting: whether the level is being prepared. steps: how many steps it has
    // had. world: 0 while the legal screens are up. textloaded: whether START can end the intro text.
    // nextroom: the room loading behind the current one, -1 for none. doorwaits: whether a door waits for it.
    vars.GameCube = new Dictionary<string, uint> {
        { "level", 0x804093AC }, { "saveslot", 0x80408234 }, { "door", 0x801DC964 },
        { "scene", 0x8040AFAC }, { "cutscenes", 0x801DF4E0 },
        { "levels", 0x801D68E0 }, { "introtext", 0x8040A654 },
        { "bought", 0x803E0458 },
    };
    vars.Patch2 = new Dictionary<string, uint> {
        { "level", 0x771444 }, { "saveslot", 0x77C244 }, { "door", 0x79B0E0 },
        { "scene", 0x32DCA68 }, { "cutscenes", 0x7687A0 },
        { "levels", 0x76C0E8 }, { "introtext", 0x79ABF8 },
        { "bought", 0x32D8A60 },
        { "restart", 0x76A028 }, { "fade", 0x7722E0 }, { "starting", 0x32D85C0 },
        { "steps", 0x32D8AB4 }, { "world", 0x77220C }, { "textloaded", 0x7721F0 },
        { "nextroom", 0x32D2350 }, { "doorwaits", 0x32D21E8 },
    };
    vars.Japanese = new Dictionary<string, uint> {
        { "level", 0x772434 }, { "saveslot", 0x77BE74 }, { "door", 0x7993A0 },
        { "scene", 0x32A02E8 }, { "cutscenes", 0x7697A0 },
        { "levels", 0x76D0D8 }, { "introtext", 0x798EB8 },
        { "bought", 0x329C2E0 },
        { "restart", 0x76B028 }, { "fade", 0x7732D0 }, { "starting", 0x329BE40 },
        { "steps", 0x329C334 }, { "world", 0x7731FC }, { "textloaded", 0x7731E0 },
        { "nextroom", 0x3295BD0 }, { "doorwaits", 0x3295A68 },
    };

    // How many milliseconds closing a PC game can stop Game Time for. Without a limit it would be a break
    // that isn't timed.
    vars.MaxRestart = 10000;

    // Whether this version is the one running: its level table has the Diner's path.
    vars.IsVersion = (Func<Process, Dictionary<string, uint>, bool>)((process, version) => {
        var pointer = process.ReadBytes(new IntPtr((long)version["levels"] + 123 * 0xA8 + 8), 4);
        if (pointer == null) return false;
        var path = process.ReadBytes(new IntPtr(BitConverter.ToInt32(pointer, 0)), 10);
        return path != null && Encoding.ASCII.GetString(path) == "Map\\Map_E\0";
    });
    // The same for the GameCube version, which Dolphin has in a 32 MiB mapping. Another game's doesn't
    // count, nor does another region's version of this one, which has everything somewhere else.
    vars.IsMem1 = (Func<Process, IntPtr, bool>)((process, mem1) => {
        var pointer = process.ReadBytes(mem1 + (int)(vars.GameCube["levels"] - 0x80000000 + 123 * 0xA8 + 8), 4);
        if (pointer == null) return false;
        Array.Reverse(pointer);
        uint address = BitConverter.ToUInt32(pointer, 0);
        if (address < 0x80000000 || address >= 0x81800000) return false;
        var path = process.ReadBytes(mem1 + (int)(address - 0x80000000), 10);
        return path != null && Encoding.ASCII.GetString(path) == "Map\\Map_E\0";
    });
    vars.FindMem1 = (Func<Process, IntPtr>)(process => {
        foreach (var page in process.MemoryPages(true))
            if (page.Type == MemPageType.MEM_MAPPED && (long)page.RegionSize == 0x2000000
                && vars.IsMem1(process, page.BaseAddress))
                return page.BaseAddress;
        return IntPtr.Zero;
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

    // Story's outro levels, which lead only to their chapter's status screen. Dooku's is 82.
    vars.Outros = new HashSet<int> { 5, 12, 21, 30, 31, 42, 59, 60, 74, 82, 95, 96 };
    // Whether this is a chapter's status screen, the last of its levels above. The game requests it when
    // the outro ends or, for a chapter without one and in Free Play, when the chapter's last level does.
    vars.IsStatus = (Func<int, bool>)(level => chapters.Any(c => c[1] == level));

    // The outros that are cutscenes in their chapter's last level, in the game's list of cutscenes.
    // Darth Vader's is another one if the players are a certain pair of characters.
    vars.OutroScenes = new Dictionary<string, int[]> {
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

    // Nocuts Noships can skip status screens. It then goes from a chapter's last level to the next
    // chapter or the Diner when the game requests the outro, which never loads, so this is where the
    // chapter ends. If a request for its status screen is seen after this, that doesn't count again.
    vars.SkippedOutro = (Func<int, int, bool>)((from, to) => {
        if (from == to || vars.Outros.Contains(from) || vars.Outros.Contains(to)) return false;
        long now = Stopwatch.GetTimestamp(), last;
        foreach (int outro in vars.Outros)
            if (lastSeen.TryGetValue("request " + outro, out last) && now - last <= Stopwatch.Frequency) {
                bool first = vars.Ended != vars.ChapterOf(outro);
                vars.Ended = vars.ChapterOf(outro);
                return first;
            }
        return false;
    });

    // Ends this chapter, and says whether that splits. Its outro and its status screen come after each
    // other, and only the first that splits counts. Unless Nocuts Noships skips status screens, it loads
    // a level of a vehicle chapter and ends it at once, so the end of one only counts after 30 seconds
    // in the chapter. Really playing one takes minutes.
    var vehicles = new HashSet<int> { 23, 76, 86 }; // Podrace, Gunship and Dogfight
    vars.End = (Func<int, bool>)(chapter => {
        bool first = chapter != -1 && vars.Ended != chapter;
        vars.Ended = chapter;
        bool played = vars.Chapter == chapter
            && Stopwatch.GetTimestamp() - vars.ChapterSince >= 30 * Stopwatch.Frequency;
        return first && (played || !vehicles.Contains(chapter));
    });
}

init {
    vars.Closed = null;
    vars.Version = null;
    vars.Mem1 = IntPtr.Zero;
    vars.NextScan = 0L;
    vars.HasSample = false;
}

update {
    if (vars.Version == null) {
        long now = Stopwatch.GetTimestamp();
        if (now < vars.NextScan) return false;
        // Searching Dolphin's memory is slow. A PC game has to be known before its first screen.
        bool pc = game.ProcessName.ToLower() == "legostarwars";
        vars.NextScan = now + (pc ? Stopwatch.Frequency / 10 : Stopwatch.Frequency);
        if (pc) {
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

    // In the order the game changes them, so that none is seen without the one before it: a door's
    // name, then the requested level, then New Game's save slot.
    byte[] fade = gamecube ? null : word(at["fade"]);
    byte[] door = read(at["door"], 16);
    byte[] level = word(at["level"]), request = word(at["level"] + 4), saveslot = word(at["saveslot"]);
    byte[] restart = null, starting = null, steps = null, world = null, textloaded = null, nextroom = null, doorwaits = null;
    if (!gamecube) {
        restart = word(at["restart"]);
        starting = word(at["starting"]);
        steps = word(at["steps"]);
        world = word(at["world"]);
        textloaded = word(at["textloaded"]);
        doorwaits = word(at["doorwaits"]);
        nextroom = word(at["nextroom"]);
    }
    byte[] sceneplaying = word(at["scene"]), scene = word(at["scene"] + 4), introtext = word(at["introtext"]);
    byte[] bought = read(at["bought"], 18);
    if (level == null || request == null || saveslot == null || sceneplaying == null || scene == null
        || introtext == null || bought == null || door == null || (!gamecube && (fade == null || restart == null
        || starting == null || steps == null || world == null || textloaded == null || nextroom == null || doorwaits == null))) {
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
    current.introtext = BitConverter.ToSingle(introtext, 0);
    // Whether a PC game loads. Its main loop loads a level, prepares it, then steps it a frame at a time
    // until there is a request or a restart and the picture has faded out, so it loads whenever it isn't
    // stepping. It also loads while a door waits for the room behind it, which stops the game and the
    // fade out with it. Two waits inside that aren't loads: the intro text from when START can end it
    // until it has faded out, and the screens when the game starts.
    current.loading = false;
    if (!gamecube) {
        bool stepped = BitConverter.ToInt32(steps, 0) != 0;
        bool leaving = (current.request != -1 || BitConverter.ToInt32(restart, 0) != -1) && BitConverter.ToSingle(fade, 0) >= 1f;
        bool textshown = current.introtext > 0f && BitConverter.ToInt32(textloaded, 0) != 0;
        bool booting = current.level == 124 && !stepped && BitConverter.ToInt32(world, 0) == 0;
        bool frozen = BitConverter.ToInt32(doorwaits, 0) != 0 && BitConverter.ToInt32(nextroom, 0) != -1;
        current.loading = (frozen || leaving || BitConverter.ToInt32(starting, 0) != 0 || !stepped) && !textshown && !booting;
    }
    // Whether everything in the Diner's shop has been bought. Its first five hints are free, and never
    // count as bought.
    if (gamecube) {
        Array.Reverse(bought, 0, 8);
        Array.Reverse(bought, 8, 8);
        Array.Reverse(bought, 16, 2);
    }
    current.shopempty = (BitConverter.ToUInt64(bought, 0) & 0x1FE0) == 0x1FE0
        && (BitConverter.ToUInt64(bought, 8) & 0x7FFFFFFF) == 0x7FFFFFFF
        && (BitConverter.ToUInt16(bought, 16) & 0x3FF) == 0x3FF;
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

    // The first sample after attaching or reopening a game has no previous frame.
    if (!vars.HasSample) vars.LastSeen.Clear();
    if (vars.Had("level " + current.level)) old.level = current.level;
    if (vars.Had("request " + current.request)) old.request = current.request;
    if (vars.Had("door " + current.door)) old.door = current.door;
    if (vars.Had("scene " + current.sceneplaying + " " + current.scene)) {
        old.sceneplaying = current.sceneplaying;
        old.scene = current.scene;
    }
    if (vars.Had("shopempty " + current.shopempty)) old.shopempty = current.shopempty;
    if (!vars.HasSample) {
        vars.HasSample = true;
        vars.Taken = new HashSet<int>();
        vars.Laps = 0;
        vars.Ended = -1;
        vars.WipingFrom = -1;
        // The game was already in this chapter, for who knows how long.
        vars.Chapter = vars.ChapterOf(current.level);
        vars.ChapterSince = Stopwatch.GetTimestamp() - 30 * Stopwatch.Frequency;
        return false;
    }

    current.outroskipped = vars.SkippedOutro(old.level, current.level);
    int chapter = vars.ChapterOf(current.level);
    if (vars.Chapter != chapter) {
        vars.Chapter = chapter;
        vars.ChapterSince = Stopwatch.GetTimestamp();
    }
    if (vars.ChapterOf(old.level) != chapter) {
        vars.Taken.Clear();
        vars.Laps = 0;
        if (vars.Ended != chapter) vars.Ended = -1;
    }

    // The title (124) requests the Diner (123) with no save slot. Loading a save requests it too,
    // but keeps its slot.
    current.newgame = current.level == 124 && old.request != 123 && current.request == 123 && current.saveslot == -1;

    // START is pressed on a chapter's intro text.
    current.textleft = old.introtext == 1f && current.introtext < 1f;

    // The picture wipes to a level, which the game waits for before it takes the request away.
    if (old.level != current.level) vars.WipingFrom = old.level;
    int from = current.request == -1 ? vars.WipingFrom : -1;
    if (from != -1) vars.WipingFrom = -1;
    // To a chapter, from the Diner.
    current.entered = from == 123 && chapter != -1;
    // To the first part of the podrace track, from the intro. Later laps come from its other parts.
    current.racestarted = from >= 23 && from <= 26 && current.level == 27;

    // A cutscene started since the last update. Nocuts Noships ends one on its first frame, so it
    // may never be seen playing; the pointer to it still changes.
    current.scenestarted = (current.scene != old.scene && current.scene != 0)
        || (!old.sceneplaying && current.sceneplaying);
}

isLoading {
    return current.loading;
}

exit {
    // Closing a PC game and starting it again is a load, until its first screen.
    // Pausing before the timer starts would lose its start offset.
    bool active = timer.CurrentPhase == TimerPhase.Running || timer.CurrentPhase == TimerPhase.Paused;
    if (active && vars.Version != null && vars.Mem1 == IntPtr.Zero) {
        timer.IsGameTimePaused = true;
        // LiveSplit doesn't run the script while the game is closed. The init block clears vars.Closed.
        var closed = new object();
        vars.Closed = closed;
        vars.RestartTimer = new System.Threading.Timer((System.Threading.TimerCallback)(s => {
            if (object.ReferenceEquals(vars.Closed, closed)) timer.IsGameTimePaused = false;
        }), null, (int)vars.MaxRestart, System.Threading.Timeout.Infinite);
    }
}

start {
    return (settings["newgame"] && current.newgame)
        || (settings["introtext"] && current.textleft)
        || (settings["freeplay"] && current.entered)
        || (settings["rushstart"] && current.racestarted);
}

split {
    int chapter = vars.ChapterOf(current.level), requested = vars.ChapterOf(current.request);
    if (current.outroskipped) return true;
    bool ending = vars.IsStatus(current.request) || (settings["dooku"] && current.request == 82);
    if (current.request != old.request && ending && vars.End(requested)) return true;

    if (settings["shop"] && current.level == 123 && current.shopempty && !old.shopempty) return true;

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
        foreach (var end in (Dictionary<string, int[]>)vars.OutroScenes)
            if (settings[end.Key] && end.Value.Contains((int)current.cutscene) && vars.End(chapter)) return true;
    }

    // The wrong warps to the Episode I and II endings leave Ruin through this door, and the door
    // they go to has no name. The game also forgets the door when it loads the status screen, after
    // this chapter (105) has ended.
    return settings["ruinwarp"] && vars.Ended != 105 && old.door == "door_to_archive" && current.door == ""
        && current.request != 123 && current.request != 124;
}

reset {
    // LiveSplit only runs this while the timer is running or paused, so a finished NG+ run needs a
    // manual reset (LiveSplit One restarts it).
    if (settings["ngplus"]) return current.newgame;
    return settings["resetonmenu"] && current.request == 124;
}
