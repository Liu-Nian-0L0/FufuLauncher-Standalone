/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using FufuLauncher.Helpers;

namespace FufuLauncher.Models;

public enum PlayTimeRange { All, Last7Days, Last30Days, Custom }

public sealed class GamePlayTimeStats : ObservableObject
{
    public long TotalSeconds { get; private set; }
    public DateOnly? FirstRecordedDay { get; private set; }
    public long AverageSeconds => DailyRecords.Count == 0 ? 0 : TotalSeconds / DailyRecords.Count;
    public string TotalHoursFormatted => FormatDuration(TotalSeconds);
    public string AverageHoursFormatted => FormatDuration(AverageSeconds);
    public string FirstRecordText => FirstRecordedDay is { } day
        ? string.Format("PlayTime_Since".GetLocalized(), day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture))
        : "PlayTime_NoHistory".GetLocalized();

    public ObservableCollection<GamePlayTimeRecord> DailyRecords { get; } = new();

    // A range is a view of the complete store. Both endpoints are local calendar days.
    public void Refresh(IReadOnlyDictionary<string, long> daily, PlayTimeRange range, DateOnly today,
        DateOnly? from = null, DateOnly? to = null)
    {
        if (range == PlayTimeRange.Custom && (from == null || to == null || from > to))
            throw new ArgumentException("A custom range needs two dates in order.");

        var first = range switch
        {
            PlayTimeRange.Last7Days => today.AddDays(-6),
            PlayTimeRange.Last30Days => today.AddDays(-29),
            PlayTimeRange.Custom => from!.Value,
            _ => DateOnly.MinValue
        };
        var last = range == PlayTimeRange.Custom ? to!.Value : today;
        var records = new List<GamePlayTimeRecord>();
        DateOnly? earliest = null;
        long total = 0;
        foreach (var (key, seconds) in daily)
        {
            if (seconds <= 0 || !DateOnly.TryParseExact(key, "yyyy-MM-dd", CultureInfo.InvariantCulture,
                    DateTimeStyles.None, out var day) || day > today) continue;

            if (earliest == null || day < earliest) earliest = day;
            if (day < first || day > last) continue;
            total += seconds;
            records.Add(new GamePlayTimeRecord(day, seconds));
        }

        records.Sort((a, b) => b.Date.CompareTo(a.Date));
        // Avoid replacing the whole list on every timer tick (scroll position).
        if (records.Count != DailyRecords.Count || !records.Select(r => r.Date).SequenceEqual(DailyRecords.Select(r => r.Date)))
        {
            DailyRecords.Clear();
            foreach (var record in records) DailyRecords.Add(record);
        }
        else
        {
            for (var i = 0; i < records.Count; i++)
                if (records[i] != DailyRecords[i]) DailyRecords[i] = records[i];
        }

        FirstRecordedDay = earliest;
        TotalSeconds = total;
        OnPropertyChanged(nameof(FirstRecordText));
        OnPropertyChanged(nameof(TotalHoursFormatted));
        OnPropertyChanged(nameof(AverageHoursFormatted));
    }

    internal static string FormatDuration(long seconds) => seconds switch
    {
        >= 3600 => $"{seconds / 3600}h {seconds / 60 % 60:00}m",
        >= 60 => $"{seconds / 60}m {seconds % 60:00}s",
        _ => $"{seconds}s"
    };
}

public sealed record GamePlayTimeRecord(DateOnly Date, long PlayTimeSeconds)
{
    public string DisplayDate => Date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    public string DayOfWeek => $"Day_{Date.DayOfWeek}".GetLocalized();
    public string DisplayTime => GamePlayTimeStats.FormatDuration(PlayTimeSeconds);
}
