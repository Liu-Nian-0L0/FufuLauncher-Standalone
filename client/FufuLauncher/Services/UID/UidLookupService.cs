/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Diagnostics;
using System.Text.Encodings.Web;
using System.Text.Json;
using FufuLauncher.Contracts.Services;
using FufuLauncher.Services;
using FufuLauncher.Helpers;

namespace FufuLauncher.Services.UID;

public class UidLookupService : IUidLookupService
{
    private const string BeyondLocalRelativePath = @"AppData\LocalLow\miHoYo\原神\BeyondLocal";

    public Task<IReadOnlyList<string>> LoadAndWriteUidsAsync()
    {
        var entries = ReadUidsFromBeyondLocal();
        var uids = new string[entries.Count];
        for (var i = 0; i < entries.Count; i++) uids[i] = entries[i].Uid;
        return Task.FromResult<IReadOnlyList<string>>(uids);
    }

    private static List<UidEntry> ReadUidsFromBeyondLocal()
    {
        var result = new List<UidEntry>();

        try
        {
            var userProfile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            if (string.IsNullOrEmpty(userProfile))
            {
                DebugLog.Info("UidLookupService", "[UidLookupService] Failed to get user directory");
                return result;
            }

            var beyondLocalDir = Path.Combine(userProfile, BeyondLocalRelativePath);
            if (!Directory.Exists(beyondLocalDir))
            {
                DebugLog.Info("UidLookupService", $"[UidLookupService] Directory does not exist: {beyondLocalDir}");
                return result;
            }

            foreach (var dir in Directory.EnumerateDirectories(beyondLocalDir))
            {
                var name = Path.GetFileName(dir);
                if (string.IsNullOrEmpty(name)) continue;
                if (!IsAllDigits(name)) continue;
                if (result.Any(e => string.Equals(e.Uid, name, StringComparison.Ordinal))) continue;

                result.Add(new UidEntry
                {
                    Uid = name,
                    UpdatedAt = Directory.GetLastWriteTime(dir)
                });
            }

            result.Sort((a, b) => string.CompareOrdinal(a.Uid, b.Uid));
        }
        catch (Exception ex)
        {
            DebugLog.Info("UidLookupService", $"[UidLookupService] Failed to read UID - {ex.Message}");
        }

        return result;
    }

    private sealed class UidEntry
    {
        public string Uid
        {
            get;
            set;
        } = string.Empty;

        public DateTime UpdatedAt
        {
            get;
            set;
        }
    }

    private static bool IsAllDigits(string s)
    {
        if (string.IsNullOrEmpty(s)) return false;
        for (int i = 0; i < s.Length; i++)
        {
            if (!char.IsDigit(s[i])) return false;
        }

        return true;
    }

}