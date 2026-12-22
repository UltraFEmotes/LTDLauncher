using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;

namespace LTDLauncher;

public static class NativeBridgeGate
{
    private const string PackageId = "LTDSDKMenuFocus";
    internal const string FramingId = "LTDSDKMenuFramingDemo";
    internal const string FramingName = "LTDSDK Early Menu Layout Framing Demo";
    internal static IReadOnlyList<string> PackageIds { get; } = [PackageId, FramingId];
    internal static bool IsFraming(string id) => id.Equals(FramingId, StringComparison.OrdinalIgnoreCase);
    internal static bool IsReservedId(string id) => PackageIds.Contains(id, StringComparer.OrdinalIgnoreCase);
    internal static string PackageDirectory(string root, string id = PackageId) => Path.Combine(root, "sdk-native", "dist", id);
    private const string GameKey = "LTDSDK_PREFLIGHT_GAME_SHA256";
    internal const string FramingKey = "LTDSDK_LAYOUT_FRAMING_DEMO";
    private const string RuntimeKey = "LTDSDK_PREFLIGHT_RUNTIME_SHA256";
    internal sealed record ReviewPin(string ManifestHash, string PackageHash, string GameHash,
        string RuntimeHash, string Revision, string Version);
    private static readonly ReviewPin Reviewed = new(
        "b3eff9301155d54389d7c7d894327b8acb4e54099818cb108357e8bde0f3b099",
        "fe83bca8150f1217723a7a453df770f30c4852148368d7d51d955c4d2bdedbf6",
        "09786b7dcb1174dd294f7abe6e37d8b582624e39f6f53f16e61d8d74dfb97042",
        "5d5bf2652e17be9d47601fadfa2e0e87c41db3eb9f286d23cc52aa8d1c05c8a3",
        "b7ba15075e7303f79b2f941f09d30003f49aa80c", "1.0.0");

    private static readonly ReviewPin FramingReviewed = Reviewed with
    {
        ManifestHash = "0621d99f4a7addae88b41ed5d24a3e54d9e5931663fd8b6be1c3c560e9d5d20c",
        PackageHash = "5ad43223b2ed5fe0c18e28357f9df6cb97cb8743c0904affd5c82a9e3dddc90c"
    };

    internal static void RequireExclusive(IReadOnlyList<LocalMod> packages)
    {
        if (packages.Any(p => IsFraming(p.Manifest.Id)) && packages.Count != 1)
            throw new InvalidOperationException("Enable only the Menu Framing Demo for this visit, with other mods off.");
        if (packages.Any(p => IsReservedId(p.Manifest.Id)) && packages.Count(p => p.HasCode) != 1)
            throw new InvalidOperationException("Use only one reviewed SDK plugin, without other native mods.");
    }

    public static void RemoveInherited(IDictionary<string, string?> environment)
    {
        foreach (var key in environment.Keys.Where(k =>
            k.Equals(GameKey, StringComparison.OrdinalIgnoreCase) ||
            k.Equals(RuntimeKey, StringComparison.OrdinalIgnoreCase) || k.Equals(FramingKey, StringComparison.OrdinalIgnoreCase)).ToArray())
            environment.Remove(key);
    }

    public static void ApplyIfReviewed(NativeProject project, ModStage stage,
        IDictionary<string, string?> environment) => ApplyPinned(project, stage, environment, stage.Packages.Any(p => IsFraming(p.Manifest.Id)) ? FramingReviewed : Reviewed);

    internal static void ApplyPinned(NativeProject project, ModStage stage,
        IDictionary<string, string?> environment, ReviewPin expected)
    {
        RemoveInherited(environment);
        var selected = stage.Packages.Where(p =>
            IsReservedId(p.Manifest.Id)).ToArray();
        if (selected.Length == 0) return;
        RequireExclusive(stage.Packages);
        if (selected.Length != 1)
            throw new InvalidOperationException("The reviewed SDK plugin cannot share its preflight with another native mod.");

        var mod = selected[0];
        var manifest = mod.Manifest;
        var root = project.ProjectRoot;
        bool framing = IsFraming(manifest.Id);
        var id = framing ? FramingId : PackageId;
        var owned = PackageDirectory(root, id);
        if (!string.Equals(Path.GetFullPath(mod.Folder), owned, StringComparison.OrdinalIgnoreCase)
            || manifest.Id != id || manifest.Name != (framing ? FramingName : "LTDSDK Menu Focus Observer")
            || manifest.Version != "0.1.0" || manifest.GameVersion != expected.Version
            || manifest.Kind != "native" || manifest.EntryPoint != "plugin.dll")
            throw new InvalidOperationException("The SDK plugin is not the reviewed local package.");

        if (project.Inspect().Version != expected.Version)
            throw new InvalidOperationException("The reviewed SDK plugin requires the exact game version in its local preflight.");

        try
        {
            RequireHash(root, Path.Combine(owned, "mod.json"), expected.ManifestHash,
                "The SDK plugin manifest does not match the reviewed package.", 16384);
            RequireHash(root, Path.Combine(owned, "plugin.dll"), expected.PackageHash,
                "The SDK plugin DLL does not match the reviewed package.", 33554432);
            RequireHash(root, Path.Combine(stage.Mods, id, "plugin.dll"), expected.PackageHash,
                "The staged SDK plugin DLL does not match the reviewed copy.", 33554432);

            // The reviewed checkout uses a detached HEAD. Ref indirection is intentionally
            // unsupported; the launcher never runs Git or follows arbitrary reference paths.
            var head = ReadSmall(root, Path.Combine(project.Upstream, ".git", "HEAD"), 256).Trim();
            if (!Matches(head, expected.Revision))
                throw new InvalidOperationException("The project runtime revision differs from the reviewed SDK plugin preflight.");

            var trust = Path.Combine(root, "sdk-native", "local-trust.json");
            using var document = JsonDocument.Parse(ReadSmall(root, trust, 16384));
            var record = document.RootElement;
            if (record.ValueKind != JsonValueKind.Object ||
                !record.TryGetProperty("schema", out var schema) || schema.ValueKind != JsonValueKind.Number ||
                !schema.TryGetInt32(out int revision) || revision != 1 ||
                !Matches(Value(record, "version"), expected.Version) ||
                !Matches(Value(record, "runtime_commit"), expected.Revision) ||
                !Matches(Value(record, "game_sha256"), expected.GameHash) ||
                !Matches(Value(record, "runtime_sha256"), expected.RuntimeHash))
                throw new InvalidOperationException("The local SDK plugin preflight is missing expected reviewed build metadata.");

            RequireHash(root, Path.Combine(project.Work, "tomodachi_game.dll"), expected.GameHash,
                "The compiled game DLL differs from the reviewed SDK plugin preflight.");
            RequireHash(root, project.GameExecutable, expected.RuntimeHash,
                "The native runtime EXE differs from the reviewed SDK plugin preflight.");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            throw new InvalidOperationException("Could not read the reviewed SDK plugin files or local preflight.", ex);
        }

        // Inject only the two cooperative digests for the approved runtime child.
        // Stock, external, and other native mods get neither variable.
        environment[GameKey] = expected.GameHash.ToLowerInvariant();
        environment[RuntimeKey] = expected.RuntimeHash.ToLowerInvariant();
        if (framing) environment[FramingKey] = "1";
    }

    private static bool Matches(string? value, string expected) =>
        string.Equals(value, expected, StringComparison.OrdinalIgnoreCase);

    private static string? Value(JsonElement record, string property) =>
        record.TryGetProperty(property, out var item) && item.ValueKind == JsonValueKind.String
            ? item.GetString() : null;

    private static string ReadSmall(string root, string path, int limit)
    {
        using var file = OpenOwned(root, path, limit);
        using var reader = new StreamReader(file);
        return reader.ReadToEnd();
    }

    private static void RequireHash(string root, string path, string expected, string error, long limit = 1500000000)
    {
        using var file = OpenOwned(root, path, limit);
        if (!Matches(Convert.ToHexString(SHA256.HashData(file)), expected))
            throw new InvalidOperationException(error);
    }

    private static FileStream OpenOwned(string root, string path, long limit)
    {
        string absolute = Path.GetFullPath(path);
        string owner = Path.GetFullPath(root);
        string relative = Path.GetRelativePath(owner, absolute);
        if (relative is "." or ".." || relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal)
            || Path.IsPathFullyQualified(relative))
            throw new InvalidOperationException("The SDK plugin preflight path escaped the local project.");
        var segmentPath = owner;
        CheckRegular(segmentPath);
        foreach (string part in relative.Split(Path.DirectorySeparatorChar))
        {
            segmentPath = Path.Combine(segmentPath, part);
            CheckRegular(segmentPath);
        }
        var stream = new FileStream(absolute, FileMode.Open, FileAccess.Read, FileShare.Read);
        if (stream.Length <= 0 || stream.Length > limit)
        {
            stream.Dispose();
            throw new InvalidOperationException("A reviewed SDK plugin file has an unexpected size.");
        }
        return stream;
    }

    private static void CheckRegular(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("The reviewed SDK plugin preflight does not use linked files or folders.");
    }
}
