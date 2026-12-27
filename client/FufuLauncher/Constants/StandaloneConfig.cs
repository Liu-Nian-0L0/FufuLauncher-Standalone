/*
Copyright (c) FufuLauncher Dev Team and standalone contributors.
Licensed under the MIT License.

Single, operator-editable configuration for the standalone build. URL constants
that still exist in ApiEndpoints are resolved from here, never from the former
developer's hosts. The file beside the executable is `standalone.json`; the
FUFU_STANDALONE_CONFIG environment variable can point to another file.
*/
using System.Diagnostics;
using System.Text.Json;
using FufuLauncher.Services;

namespace FufuLauncher.Constants;

public sealed class StandaloneConfig
{
    // Local-only default. A deployment can set its own HTTPS origin in standalone.json.
    public const string DefaultServerBaseUrl = "http://127.0.0.1:8765";

    private static readonly object Sync = new();
    private static StandaloneConfig? _current;

    public static StandaloneConfig Current
    {
        get
        {
            if (_current is null)
            {
                lock (Sync)
                {
                    _current ??= Load();
                }
            }
            return _current;
        }
    }

    /// <summary>Public base URL of our own backend, without a trailing slash.</summary>
    public string ServerBaseUrl { get; set; } = DefaultServerBaseUrl;

    public bool UpdateFeed { get; set; } = false;
    public bool Announcements { get; set; } = true;
    public bool HelpDocs { get; set; } = false;

    // Features whose original implementation required the former developer's
    // account/community services. They stay off until a first-party replacement
    // is implemented; turning a flag on alone is not sufficient.
    public bool PluginStore { get; set; } = false;
    public bool CloudSync { get; set; } = false;
    public bool Telemetry { get; set; } = false;
    public bool DeveloperPortal { get; set; } = false;
    public bool OnlineBackgrounds { get; set; } = false;
    public bool CommunityForum { get; set; } = false;

    public int HttpTimeoutSeconds { get; set; } = 10;

    public string? LoadWarning { get; private set; }

    public static string ConfigPath
    {
        get
        {
            var overridePath = Environment.GetEnvironmentVariable("FUFU_STANDALONE_CONFIG");
            return !string.IsNullOrWhiteSpace(overridePath)
                ? overridePath.Trim()
                : Path.Combine(AppContext.BaseDirectory, "standalone.json");
        }
    }

    public string Endpoint(string relativePath)
    {
        if (string.IsNullOrWhiteSpace(relativePath))
        {
            return ServerBaseUrl;
        }
        return $"{ServerBaseUrl.TrimEnd('/')}/{relativePath.TrimStart('/')}";
    }

    public TimeSpan HttpTimeout => StandaloneEndpoint.Timeout(HttpTimeoutSeconds);

    public static bool IsAllowedServerUrl(string? value, out Uri? uri) =>
        StandaloneEndpoint.TryBase(value, out uri);

    public static StandaloneConfig Load()
    {
        var path = ConfigPath;
        if (!File.Exists(path))
        {
            return new StandaloneConfig();
        }

        try
        {
            var json = File.ReadAllText(path);
            var loaded = JsonSerializer.Deserialize<StandaloneConfig>(json, new JsonSerializerOptions
            {
                PropertyNameCaseInsensitive = true,
                ReadCommentHandling = JsonCommentHandling.Skip,
                AllowTrailingCommas = true
            }) ?? new StandaloneConfig();

            loaded.Normalize();
            return loaded;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            Debug.WriteLine($"[StandaloneConfig] Could not load {path}: {ex.Message}; using defaults");
            return new StandaloneConfig { LoadWarning = "Could not read standalone.json; using defaults." };
        }
    }

    public void Normalize()
    {
        var candidate = ServerBaseUrl?.Trim() ?? string.Empty;
        if (IsAllowedServerUrl(candidate, out var uri))
        {
            // Keep any path prefix (reverse proxies are allowed to use one).
            ServerBaseUrl = uri!.GetLeftPart(UriPartial.Path).TrimEnd('/');
        }
        else
        {
            LoadWarning = "Invalid ServerBaseUrl; using the default server.";
            ServerBaseUrl = DefaultServerBaseUrl;
        }

        HttpTimeoutSeconds = Math.Clamp(HttpTimeoutSeconds, 2, 120);

        // Telemetry was never migrated. Do not let a configuration file switch it
        // back on while there is no explicit, opt-in client implementation.
        Telemetry = false;
        // The standalone server has no store index, package or verification API.
        // A stale profile must not re-enable the original store workflow.
        PluginStore = false;
        // Archived private builds must never be offered to public clients.
        UpdateFeed = false;
    }
}
