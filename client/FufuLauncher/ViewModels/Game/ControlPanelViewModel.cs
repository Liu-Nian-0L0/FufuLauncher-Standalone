/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using FufuLauncher.Services;

namespace FufuLauncher.ViewModels;

public partial class ControlPanelViewModel(GamePlayTimeStore playTimeStore) : PlayTimeController(playTimeStore)
{
    public class InventoryItem
    {
        public int Id
        {
            get;
            set;
        }

        public string Name
        {
            get;
            set;
        }

        public string Category
        {
            get;
            set;
        }

        public int OwnedCount
        {
            get;
            set;
        }

        public int TotalRequired
        {
            get;
            set;
        }

        public int LackCount => Math.Max(0, TotalRequired - OwnedCount);

        public string IconUrl
        {
            get;
            set;
        }

        public string OwnedDisplay => OwnedCount >= 10000 ? $"{OwnedCount / 10000.0:F1}w" : OwnedCount.ToString();
        public string StatusColor => LackCount > 0 ? "#FF9664" : "#96FF96";
    }

    public class InventoryGroup
    {
        public string Category
        {
            get;
            set;
        }

        public List<InventoryItem> Items
        {
            get;
            set;
        }
    }
}