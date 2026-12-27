/*
Copyright (c) FufuLauncher Dev Team and standalone contributors.
Licensed under the MIT License.
*/
using FufuLauncher.Models;
using FufuLauncher.ViewModels;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace FufuLauncher.Views;

public sealed partial class PlayTimeCard : UserControl
{
    public PlayTimeController Controller { get; } = App.PlayTime;

    public PlayTimeCard()
    {
        InitializeComponent();
        var today = DateTimeOffset.Now;
        PlayTimeFrom.MaxDate = PlayTimeTo.MaxDate = today;
        PlayTimeFrom.Date = today.AddDays(-29);
        PlayTimeTo.Date = today;
        PlayTimeFilter.SelectionChanged += (_, _) => ApplyPlayTimeFilter();
        PlayTimeFrom.DateChanged += (_, _) => ApplyPlayTimeFilter();
        PlayTimeTo.DateChanged += (_, _) => ApplyPlayTimeFilter();
        ApplyPlayTimeFilter();
    }

    private void ApplyPlayTimeFilter()
    {
        var range = (PlayTimeRange)Math.Max(0, PlayTimeFilter.SelectedIndex);
        var custom = range == PlayTimeRange.Custom;
        PlayTimeDates.Visibility = custom ? Visibility.Visible : Visibility.Collapsed;
        DateOnly? from = PlayTimeFrom.Date is { } start ? DateOnly.FromDateTime(start.Date) : null;
        DateOnly? to = PlayTimeTo.Date is { } end ? DateOnly.FromDateTime(end.Date) : null;
        var invalid = custom && (from == null || to == null || from > to);
        PlayTimeDateError.Visibility = invalid ? Visibility.Visible : Visibility.Collapsed;
        PlayTimeSummary.Visibility = PlayTimeHistory.Visibility = invalid ? Visibility.Collapsed : Visibility.Visible;
        if (!invalid) Controller.SetPlayTimeRange(range, from, to);
    }
}
