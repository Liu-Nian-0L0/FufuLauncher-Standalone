/*
Copyright (c) FufuLauncher standalone contributors.
Licensed under the MIT License.
*/
using System.Text.Json;

namespace FufuLauncher.Services;

/// <summary>Only a configured HTTPS origin, or loopback HTTP for local deployments.</summary>
public static class StandaloneEndpoint
{
    public static bool TryBase(string? text, out Uri? uri)
    {
        uri = null;
        if (!Uri.TryCreate(text?.Trim(), UriKind.Absolute, out var value)
            || value.UserInfo.Length != 0 || value.Query.Length != 0 || value.Fragment.Length != 0
            || string.IsNullOrWhiteSpace(value.Host)) return false;

        if (value.Scheme != Uri.UriSchemeHttps && !(value.Scheme == Uri.UriSchemeHttp && value.IsLoopback))
            return false;

        uri = value;
        return true;
    }

    public static bool IsLocalPage(string? server, string? address)
    {
        if (!TryBase(server, out var root) || !Uri.TryCreate(address, UriKind.Absolute, out var page)
            || page.UserInfo.Length != 0) return false;
        var prefix = new Uri(root!.GetLeftPart(UriPartial.Path).TrimEnd('/') + "/");
        return prefix.IsBaseOf(page) && prefix.Scheme == page.Scheme
            && prefix.IdnHost.Equals(page.IdnHost, StringComparison.OrdinalIgnoreCase)
            && prefix.Port == page.Port;
    }

    public static TimeSpan Timeout(int seconds) => TimeSpan.FromSeconds(Math.Clamp(seconds, 2, 120));
}

/// <summary>One bounded request. No fallback to a former host, redirects, cookies or file downloads.</summary>
public sealed class AnnouncementClient : IDisposable
{
    private readonly HttpClient _http;

    public AnnouncementClient(HttpMessageHandler? handler = null)
    {
        _http = new HttpClient(handler ?? new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
        {
            Timeout = System.Threading.Timeout.InfiniteTimeSpan,
            MaxResponseContentBufferSize = 256 * 1024
        };
        _http.DefaultRequestHeaders.UserAgent.ParseAdd("FufuLauncher");
    }

    public async Task<string?> ReadAsync(string? server, int seconds, CancellationToken cancellation = default)
    {
        if (!StandaloneEndpoint.TryBase(server, out var root)) return null;
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        deadline.CancelAfter(StandaloneEndpoint.Timeout(seconds));
        try
        {
            var endpoint = root!.GetLeftPart(UriPartial.Path).TrimEnd('/') + "/announcement.json";
            var json = await _http.GetStringAsync(endpoint, deadline.Token).ConfigureAwait(false);
            using var document = JsonDocument.Parse(json);
            var obj = document.RootElement;
            if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty("Info", out var info)
                || info.ValueKind != JsonValueKind.String) return null;
            var address = info.GetString();
            return StandaloneEndpoint.IsLocalPage(server, address) ? address : null;
        }
        catch (Exception ex) when (ex is JsonException or HttpRequestException or OperationCanceledException or IOException)
        {
            return null;
        }
    }

    public void Dispose() => _http.Dispose();
}
