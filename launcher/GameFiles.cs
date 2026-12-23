using System.IO;
using System.Runtime.InteropServices;

namespace LTDLauncher;

/// <summary>
/// v0.2.0: can Windows load the shader compiler the game opens while it starts (ssbu_glslang.dll)? It is the only game file
/// that needs Microsoft's Visual C++ Runtime: without that runtime the game closed at once with "FATAL: ssbu_glslang.dll
/// cannot be loaded" at the end of a long log (reported 23 Dec 2026). Checked before a visit, so the player is told what to do.
/// </summary>
public static class GameFiles
{
    public const string Compiler = "ssbu_glslang.dll";
    /// <summary>Microsoft's own permanent address of the current runtime installer (x64).</summary>
    public const string RuntimeDownload = "https://aka.ms/vs/17/release/vc_redist.x64.exe";
    public const string RuntimeText = "The game needs the Microsoft Visual C++ Runtime (x64), and this PC does not have it, or has a version that is too old.";

    public enum Trouble { None, Runtime, Missing, Damaged }

    /// <summary>Tries to load the file as the game does and lets it go again. A copy that has gone missing is put back from the
    /// downloaded runtime package (build\runtime) first.</summary>
    public static Trouble Check(NativeProject project, Func<string, int>? load = null)
    {
        var file = Path.Combine(project.Work, Compiler);
        if (!File.Exists(file))
        {
            var spare = Path.Combine(project.Build, "runtime", Compiler);
            if (!File.Exists(spare)) return Trouble.Missing;
            File.Copy(spare, file);
        }
        return (load ?? TryLoad)(file) switch
        {
            0 => Trouble.None,
            126 or 127 => File.Exists(file) ? Trouble.Runtime : Trouble.Missing,     // a library it needs is not there, or lacks a function
            _ => Trouble.Damaged
        };
    }

    public static string Describe(Trouble trouble) => trouble switch
    {
        Trouble.Runtime => RuntimeText,
        Trouble.Missing => $"{Compiler} is missing from the game's folder. An antivirus may have removed it: allow the LTDLauncher folder there, then set up the game again.",
        Trouble.Damaged => $"Windows cannot open {Compiler} in the game's folder: it is damaged, or an antivirus blocks it. Allow the LTDLauncher folder there, delete that file and try again.",
        _ => ""
    };

    /// <summary>0, or the Windows error (126: a library it needs is missing, 127: that library is too old, 193: damaged).</summary>
    private static int TryLoad(string file)
    {
        SetThreadErrorMode(0x8001, out uint before);           // no message box of Windows' own
        try
        {
            var module = LoadLibraryExW(file, 0, 0x8);         // its own folder first, then the system's, as in the game
            if (module == 0) return Marshal.GetLastWin32Error() is var e and not 0 ? e : -1;
            FreeLibrary(module);
            return 0;
        }
        finally { SetThreadErrorMode(before, out _); }
    }

    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)] private static extern nint LoadLibraryExW(string file, nint reserved, uint flags);
    [DllImport("kernel32")] private static extern bool FreeLibrary(nint module);
    [DllImport("kernel32")] private static extern bool SetThreadErrorMode(uint mode, out uint before);
}