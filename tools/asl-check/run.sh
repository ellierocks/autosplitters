#!/bin/sh
# Compiles lsw1/lsw1.asl and runs lsw1/scenarios.txt through it, as desktop LiveSplit would.
# Needs the .NET 10 SDK; DOTNET names another dotnet to use.
set -eu
cd "$(dirname "$0")"
mkdir -p obj
# Each action is a block that starts and ends in the first column. LiveSplit compiles each as the
# body of a method like this one.
awk '
BEGIN {
    print "using System; using System.Collections.Generic; using System.Diagnostics; using System.Dynamic;"
    print "using System.IO; using System.Linq; using System.Text; using System.Threading;"
    print "using Process = Fake.Process; using Stopwatch = Fake.Stopwatch; using MemPageType = Fake.MemPageType; using TimerPhase = Fake.TimerPhase;"
    print "public static class Script {"
}
/^state\(/ { next }
/^[a-z][A-Za-z]* \{$/ {
    print "public static dynamic " $1 "(dynamic old, dynamic current, dynamic vars, Process game, dynamic settings, ref double refreshRate, Fake.Timer timer) {"
    print "#line " NR + 1 " \"../../../lsw1/lsw1.asl\""
    inside = 1; next
}
/^\}$/ && inside { print "; return null; }"; inside = 0; next }
inside { print }
END { print "}" }
' ../../lsw1/lsw1.asl > obj/Script.cs
exec "${DOTNET:-dotnet}" run --project asl-check.csproj -- ../../lsw1/scenarios.txt
