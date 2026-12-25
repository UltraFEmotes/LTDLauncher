using System.Buffers.Binary;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;

namespace LTDLauncher;

/// <summary>v0.3.0: "Playing Living the Dream Launcher" in Discord while the game runs. Talks only to the Discord app on this PC,
/// through the pipe that app opens for games. Says which island (unless the player hides the name), how many mods are on and since when.
/// The picture is the icon of the application at Discord. Without Discord nothing happens; when it is opened later, the status appears then. Closing the pipe takes it away.</summary>
public sealed class DiscordStatus : IDisposable
{
    public const string AppId = "1585798725786148896";      // the launcher's public number at Discord, not a key
    public const string Page = "https://gamebanana.com/tools/25569";
    const int Handshake = 0, Frame = 1, Close = 2, Ping = 3, Pong = 4;
    readonly CancellationTokenSource stop = new();

    /// <summary>Starts in the background; never throws and never holds up the game.
    /// island: asked in the background, because reading a save takes a moment; null: the name stays hidden.</summary>
    public static DiscordStatus Start(int mods, Func<string?>? island = null, string pipe = "discord-ipc-", int retryMs = 30000)
    {
        var status = new DiscordStatus();
        var since = DateTimeOffset.UtcNow;
        _ = Task.Run(() =>
        {
            string? name = null;
            try { name = island?.Invoke(); }
            catch (Exception) { }      // a new island, or a save that cannot be read: "On the island"
            return status.Run(Activity(mods, since, Environment.ProcessId, name), pipe, retryMs);
        });
        return status;
    }

    public static string Activity(int mods, DateTimeOffset since, int pid, string? island = null) => JsonSerializer.Serialize(new
    {
        cmd = "SET_ACTIVITY",
        nonce = Guid.NewGuid().ToString(),
        args = new
        {
            pid,
            activity = new
            {
                details = string.IsNullOrWhiteSpace(island) ? "On the island" : "On " + (island.Trim() is { Length: > 60 } long_ ? long_[..60] : island.Trim()),
                state = mods == 0 ? "No mods" : mods == 1 ? "1 mod" : mods + " mods",
                timestamps = new { start = since.ToUnixTimeSeconds() },
                buttons = new[] { new { label = "Download", url = Page } }
            }
        }
    });

    async Task Run(string activity, string pipe, int retryMs)
    {
        while (!stop.IsCancellationRequested)
        {
            for (int i = 0; i < 10 && !stop.IsCancellationRequested; i++)
            {
                try
                {
                    using var client = new NamedPipeClientStream(".", pipe + i, PipeDirection.InOut, PipeOptions.Asynchronous);
                    await client.ConnectAsync(200, stop.Token);
                    await Talk(client, activity);
                }
                catch (Exception e) when (e is IOException or TimeoutException or OperationCanceledException or UnauthorizedAccessException
                                              or InvalidOperationException or InvalidDataException or JsonException) { }
            }
            try { await Task.Delay(retryMs, stop.Token); }
            catch (OperationCanceledException) { }
        }
    }

    async Task Talk(Stream pipe, string activity)
    {
        await Send(pipe, Handshake, JsonSerializer.Serialize(new { v = 1, client_id = AppId }));
        bool shown = false;
        while (true)      // until Discord or the launcher closes the pipe
        {
            var (kind, text) = await Receive(pipe);
            if (kind == Close) return;
            if (kind == Ping) await Send(pipe, Pong, text);
            if (kind != Frame || shown) continue;
            using var message = JsonDocument.Parse(text);
            if (message.RootElement.TryGetProperty("evt", out var evt) && evt.ValueKind == JsonValueKind.String && evt.GetString() == "READY")
            {
                await Send(pipe, Frame, activity);
                shown = true;
            }
        }
    }

    async Task Send(Stream pipe, int kind, string text)
    {
        var body = Encoding.UTF8.GetBytes(text);
        var message = new byte[8 + body.Length];
        BinaryPrimitives.WriteInt32LittleEndian(message, kind);
        BinaryPrimitives.WriteInt32LittleEndian(message.AsSpan(4), body.Length);
        body.CopyTo(message, 8);
        await pipe.WriteAsync(message, stop.Token);
        await pipe.FlushAsync(stop.Token);
    }

    async Task<(int Kind, string Text)> Receive(Stream pipe)
    {
        var head = new byte[8];
        await pipe.ReadExactlyAsync(head, stop.Token);
        int length = BinaryPrimitives.ReadInt32LittleEndian(head.AsSpan(4));
        if (length < 0 || length > 1 << 20) throw new InvalidDataException("Not a message from Discord.");
        var body = new byte[length];
        await pipe.ReadExactlyAsync(body, stop.Token);
        return (BinaryPrimitives.ReadInt32LittleEndian(head), Encoding.UTF8.GetString(body));
    }

    public void Dispose() => stop.Cancel();
}
