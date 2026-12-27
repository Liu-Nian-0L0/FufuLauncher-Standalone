/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Text.Json.Serialization;

namespace FufuLauncher.Models;

public sealed class PlayTimeSegment
{
    [JsonPropertyName("start")]
    public long Start
    {
        get;
        set;
    }

    [JsonPropertyName("end")]
    public long End
    {
        get;
        set;
    }
}

public sealed class PlayTimeLocalSummary
{
    public int TotalDays
    {
        get;
        init;
    }

    public long TotalSeconds
    {
        get;
        init;
    }

    public int SegmentCount
    {
        get;
        init;
    }

    public long SegmentedSeconds
    {
        get;
        init;
    }

    public long LegacySeconds
    {
        get;
        init;
    }
}