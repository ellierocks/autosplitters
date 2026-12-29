// Stands in for LiveSplit and the game. See run.sh.
using System;
using System.Collections.Generic;
using System.Dynamic;
using System.IO;
using System.Linq;
using System.Text;

namespace Fake
{
    public enum MemPageType { MEM_MAPPED }

    public class Page
    {
        public MemPageType Type;
        public UIntPtr RegionSize;
        public IntPtr BaseAddress;
    }

    /// The script's clock, which the scenarios move.
    public static class Stopwatch
    {
        public static readonly long Frequency = 10000000;
        public static long Now = Frequency * 100;
        public static long GetTimestamp() { return Now; }
    }

    public class Process
    {
        public string ProcessName;
        public const long Mem1 = 0x7F0000000000;
        public readonly Dictionary<long, byte> Memory = new Dictionary<long, byte>();

        public byte[] ReadBytes(IntPtr address, int count)
        {
            var bytes = new byte[count];
            for (int i = 0; i < count; i++)
                if (!Memory.TryGetValue(address.ToInt64() + i, out bytes[i])) return null;
            return bytes;
        }

        public IEnumerable<Page> MemoryPages(bool all)
        {
            yield return new Page { RegionSize = (UIntPtr)0x2000000, BaseAddress = (IntPtr)0x10000 };
            yield return new Page { RegionSize = (UIntPtr)0x2000000, BaseAddress = new IntPtr(Mem1) };
        }
    }

    public enum TimerPhase { NotRunning, Running, Ended, Paused }

    public class Timer { public bool IsGameTimePaused; public TimerPhase CurrentPhase; }

    public class Settings
    {
        private readonly Dictionary<string, bool> values = new Dictionary<string, bool>();
        private readonly Dictionary<string, string> parents = new Dictionary<string, string>();

        public void Add(string id, bool value, string label) { Add(id, value, label, null); }

        public void Add(string id, bool value, string label, string parent)
        {
            if (parent != null && !values.ContainsKey(parent)) throw new ArgumentException(parent);
            values.Add(id, value);
            parents.Add(id, parent);
        }

        public void SetToolTip(string id, string text)
        {
            if (!values.ContainsKey(id)) throw new ArgumentException(id);
        }

        public dynamic this[string id]
        {
            get { return values[id] && (parents[id] == null || this[parents[id]]); }
            set { if (!values.ContainsKey(id)) throw new ArgumentException(id); values[id] = value; }
        }
    }
}

public static class Program
{
    private class Version
    {
        public string Name;
        public bool GameCube;
        public Dictionary<string, uint> At;
    }

    private class Run
    {
        private readonly Version version;
        private readonly Fake.Process game = new Fake.Process();
        private ExpandoObject current = new ExpandoObject();
        private readonly ExpandoObject vars = new ExpandoObject();
        public readonly Fake.Settings Settings = new Fake.Settings();
        public bool Running;
        private double rate;
        private readonly Fake.Timer timer = new Fake.Timer();
        /// Whether Game Time does what this line of a scenario says. GameCube is timed with its loads.
        public bool Timed(string line) { return timer.IsGameTimePaused == (line == "loading" && !version.GameCube); }

        public Run(Version version)
        {
            this.version = version;
            game.ProcessName = version.GameCube ? "Dolphin" : "LegoStarwars";
            // The other mapping is another GameCube game.
            for (long at = 0; version.GameCube && at < 0x200000; at += 1) game.Memory[0x10000 + at] = 0;
            Word(version.At["levels"] + 123 * 0xA8 + 8, version.GameCube ? 0x80700000 : 0x700000);
            Write(version.GameCube ? 0x80700000 : 0x700000, Encoding.ASCII.GetBytes("Map\\Map_E\0"));
            foreach (var word in "level=124 request=-1 slot=-1 door= scene=none playing=0 text=0 unbought=49 restart=-1 fade=0 starting=0 steps=1000 world=1 textloaded=1 nextroom=-1 doorwaits=0".Split(' ')) Set(word);
            Script.startup(null, null, vars, null, Settings, ref rate, null);
            Script.init(current, current, vars, game, Settings, ref rate, timer);
            if (rate != 60) throw new Exception("refresh rate " + rate);
        }

        private void Write(uint address, byte[] bytes)
        {
            long at = version.GameCube ? Fake.Process.Mem1 + (address - 0x80000000) : address;
            for (int i = 0; i < bytes.Length; i++) game.Memory[at + i] = bytes[i];
        }

        private void Word(uint address, uint value)
        {
            var bytes = BitConverter.GetBytes(value);
            if (version.GameCube) Array.Reverse(bytes);
            Write(address, bytes);
        }

        public void Set(string word)
        {
            var parts = word.Split('=');
            string value = parts[1];
            uint heap = version.GameCube ? 0x81000000 : 0x01000000;
            Func<uint> number = () => unchecked((uint)int.Parse(value));
            switch (parts[0])
            {
                case "level": Word(version.At["level"], number()); break;
                case "request": Word(version.At["level"] + 4, number()); break;
                case "slot": Word(version.At["saveslot"], number()); break;
                case "door":
                    // The game only writes the name and its end.
                    if (value == "") Write(version.At["door"], Encoding.ASCII.GetBytes("\0???????????????"));
                    Write(version.At["door"], Encoding.ASCII.GetBytes(value + "\0"));
                    break;
                case "text": Word(version.At["introtext"], BitConverter.ToUInt32(BitConverter.GetBytes(float.Parse(value)), 0)); break;
                case "playing": Word(version.At["scene"], number()); break;
                case "scene":
                    if (value == "none") { Word(version.At["scene"] + 4, 0); break; }
                    Word(version.At["scene"] + 4, heap + number() * 0x18);
                    Word(heap + number() * 0x18 + 8, version.At["cutscenes"] + number() * 0x40);
                    break;
                case "unbought":
                    // Everything in the shop is bought except the last few, in its order: hints, characters, extras.
                    var items = Enumerable.Range(5, 8).Concat(Enumerable.Range(64, 31)).Concat(Enumerable.Range(128, 10));
                    var bits = new ulong[3];
                    foreach (int item in items.Take(49 - (int)number())) bits[item / 64] |= 1UL << item % 64;
                    for (uint i = 0; i < 3; i++)
                    {
                        var bytes = i < 2 ? BitConverter.GetBytes(bits[i]) : BitConverter.GetBytes((ushort)bits[i]);
                        if (version.GameCube) Array.Reverse(bytes);
                        Write(version.At["bought"] + i * 8, bytes);
                    }
                    break;
                case "restart": case "starting": case "steps": case "world": case "textloaded":
                case "nextroom": case "doorwaits":
                    if (!version.GameCube) Word(version.At[parts[0]], number());
                    break;
                case "fade": if (!version.GameCube) Word(version.At["fade"], BitConverter.ToUInt32(BitConverter.GetBytes(float.Parse(value)), 0)); break;
                default: throw new Exception(word);
            }
        }

        /// The game closes and starts again, as another process with the same memory. LiveSplit doesn't
        /// update the script in between.
        public void Reopen()
        {
            timer.CurrentPhase = Running ? Fake.TimerPhase.Running : Fake.TimerPhase.NotRunning;
            // It only stops Game Time for so long, unless the game is found again.
            dynamic script = vars;
            script.MaxRestart = 50;
            Close(true);
            System.Threading.Thread.Sleep(300);
            if (timer.IsGameTimePaused) throw new Exception("closing the game stops Game Time for good");
            Close(true);
            Script.init(current, current, vars, game, Settings, ref rate, timer);
            System.Threading.Thread.Sleep(300);
            if (!Timed("loading")) throw new Exception("Game Time went on before the game's first screen");
            timer.IsGameTimePaused = false;
            timer.CurrentPhase = Fake.TimerPhase.NotRunning;
            Script.update(current, current, vars, game, Settings, ref rate, timer);
            Close(false);
            timer.CurrentPhase = Fake.TimerPhase.Running;
            script.MaxRestart = 10000;
            Script.init(current, current, vars, game, Settings, ref rate, timer);
            Script.update(current, current, vars, game, Settings, ref rate, timer);
            Close(true);
            current = new ExpandoObject();
            Script.init(current, current, vars, game, Settings, ref rate, timer);
        }

        private void Close(bool stops)
        {
            Script.exit(null, null, vars, null, Settings, ref rate, timer);
            if (timer.IsGameTimePaused != (stops && !version.GameCube)) throw new Exception("Game Time after the game closed");
        }

        /// One update, in LiveSplit's order.
        public string Step()
        {
            Fake.Stopwatch.Now += Fake.Stopwatch.Frequency / 60;
            var old = new ExpandoObject();
            foreach (var pair in current) ((IDictionary<string, object>)old).Add(pair);
            if (Script.update(old, current, vars, game, Settings, ref rate, timer) == false) return "";
            var action = "";
            timer.IsGameTimePaused = Script.isLoading(old, current, vars, game, Settings, ref rate, timer);
            if (Running)
            {
                if (Script.reset(old, current, vars, game, Settings, ref rate, timer) == true) { action = "reset"; Running = false; }
                else if (Script.split(old, current, vars, game, Settings, ref rate, timer) == true) action = "split";
            }
            if (!Running && Script.start(old, current, vars, game, Settings, ref rate, timer) == true)
            {
                action = action == "reset" ? "restart" : "start";
                Running = true;
            }
            return action;
        }
    }

    public static int Main(string[] args)
    {
        dynamic script = new ExpandoObject();
        double rate = 0;
        Script.startup(null, null, script, null, new Fake.Settings(), ref rate, null);
        var versions = new[] {
            new Version { Name = "GameCube", GameCube = true, At = script.GameCube },
            new Version { Name = "patch 2", At = script.Patch2 },
            new Version { Name = "Japanese", At = script.Japanese },
        };
        int ran = 0, failed = 0;
        foreach (var version in versions)
            foreach (var scenario in File.ReadAllText(args[0]).Split(new[] { "\n== " }, StringSplitOptions.None).Skip(1))
            {
                var lines = scenario.Split('\n');
                var run = new Run(version);
                run.Step();
                foreach (var line in lines.Skip(1).Where(l => l != ""))
                {
                    if (line[0] == '+') run.Settings[line.Substring(1)] = true;
                    else if (line[0] == '-') run.Settings[line.Substring(1)] = false;
                    else if (line == "reopen") run.Reopen();
                    else if (line == "run") run.Running = true;
                    else if (line == "loading" || line == "playing")
                    {
                        if (run.Timed(line)) continue;
                        Console.WriteLine(version.Name + ": " + lines[0] + ": not " + line);
                        failed++;
                    }
                    else if (line == "stop") run.Running = false;
                    else
                    {
                        var parts = line.Split(new[] { " => " }, StringSplitOptions.None);
                        var words = parts[0].Split(' ');
                        foreach (var word in words.Skip(1)) run.Set(word);
                        var actions = new List<string>();
                        int ticks = (int)Math.Ceiling(float.Parse(words[0]) * 60);
                        for (int i = 0; i < ticks; i++)
                        {
                            var action = run.Step();
                            if (action != "") actions.Add(action + (i == 0 ? "" : " late, on update " + i));
                        }
                        var got = string.Join(", ", actions);
                        if (got == (parts.Length > 1 ? parts[1] : "")) continue;
                        Console.WriteLine(version.Name + ": " + lines[0] + ": " + line + ": got \"" + got + "\"");
                        failed++;
                    }
                }
                ran++;
            }
        Console.WriteLine(ran + " scenarios, " + failed + " wrong");
        return failed == 0 && ran >= 90 ? 0 : 1;
    }
}
