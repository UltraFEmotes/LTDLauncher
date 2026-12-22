using System.IO;
using System.Text.Json;

namespace LTDLauncher;

public enum NativeConsentClick { None, No, Yes }

internal sealed class NativeConsentAttempt
{
    private readonly ModStage stage;
    private readonly string journal;
    private readonly string id = Guid.NewGuid().ToString("N");
    private readonly int nativeCount;
    private readonly bool isReviewedHook;
    private bool answered;
    private bool used;
    private bool dispatchAuthorized;
    private bool childStarted;
    private string decision = "no-explicit-yes";
    private string preflight = "not-run";

    internal NativeConsentAttempt(NativeProject project, ModStage stage)
    {
        this.stage = stage;
        nativeCount = stage.Packages.Count(mod => mod.HasCode);
        if (nativeCount == 0) throw new InvalidOperationException("No native package to approve.");
        isReviewedHook = stage.Packages.Any(mod => NativeBridgeGate.IsReservedId(mod.Manifest.Id));
        string folder = project.ProjectRoot;
        foreach (var part in new[] { "launcher", "local-data", "native-consent" })
        {
            folder = Path.Combine(folder, part);
            Directory.CreateDirectory(folder);
            if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidOperationException("Could not use the local native approval journal.");
        }
        journal = Path.Combine(folder, id + ".json");
        WriteResult();
    }

    internal bool RecordDialog(NativeConsentClick click, bool inActiveDialog, bool? result)
    {
        if (answered) throw new InvalidOperationException("A native approval attempt can only be answered once.");
        answered = true;
        decision = click == NativeConsentClick.Yes && inActiveDialog && result == true
            ? "explicit-yes"
            : click == NativeConsentClick.No ? "explicit-no" : "not-confirmed";
        WriteResult();
        return decision == "explicit-yes";
    }

    internal void AuthorizeSpawn(NativeProject project, ModStage current, IDictionary<string, string?> environment) =>
        AuthorizeCore(current, environment, () => NativeBridgeGate.ApplyIfReviewed(project, current, environment));

#if SDK_FIXTURE
    internal void AuthorizeFixture(NativeProject project, ModStage current, IDictionary<string, string?> environment,
        NativeBridgeGate.ReviewPin pin) =>
        AuthorizeCore(current, environment, () => NativeBridgeGate.ApplyPinned(project, current, environment, pin));
#endif

    private void AuthorizeCore(ModStage current, IDictionary<string, string?> environment, Action preflightCheck)
    {
        NativeBridgeGate.RemoveInherited(environment);
        if (decision != "explicit-yes" || used || !ReferenceEquals(stage, current)
            || !environment.TryGetValue("TOMO_MODS", out var path) ||
            !string.Equals(path, current.Mods, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Native code needs a fresh Yes for this exact launch.");
        used = true;
        try { preflightCheck(); }
        catch
        {
            preflight = "rejected";
            WriteResult();
            throw;
        }
        preflight = isReviewedHook ? "matched" : "not-required";
        dispatchAuthorized = true;
        WriteResult();
    }

    internal void RecordChildStarted()
    {
        if (!dispatchAuthorized) return;
        childStarted = true;
        // The decision and dispatch approval were already recorded before launching.
        try { WriteResult(); } catch (InvalidOperationException) { }
    }

    private void WriteResult()
    {
        var temp = journal + ".tmp";
        try
        {
            File.WriteAllText(temp, JsonSerializer.Serialize(new
            {
                schema = 1,
                attemptId = id,
                updatedUtc = DateTimeOffset.UtcNow,
                nativePackageCount = nativeCount,
                reviewedHook = isReviewedHook,
                decision,
                preflight,
                dispatchAuthorized,
                childStarted
            }));
            File.Move(temp, journal, overwrite: true);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new InvalidOperationException("Could not write the local native approval result.", ex);
        }
        finally
        {
            try { if (File.Exists(temp)) File.Delete(temp); }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        }
    }
}
