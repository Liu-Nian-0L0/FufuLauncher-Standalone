/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using FufuLauncher.Contracts.Services;
using FufuLauncher.Helpers;
using FufuLauncher.Services.AuthTicket;
using FufuLauncher.Services.GameServer;
using FufuLauncher.ViewModels;

namespace FufuLauncher.Services;

public partial class GameLauncherService : IGameLauncherService
{
    private readonly ILocalSettingsService _localSettingsService;
    private readonly IGameConfigService _gameConfigService;
    private readonly ControlPanelViewModel _controlPanelModel;
    private readonly GameServerConfigurationService _gameServerConfigurationService;
    private readonly IScreenshotService _screenshotService;
    private readonly IAuthTicketService _authTicketService;
    private readonly AccountManager _accountManager;
    private readonly GameRegistrySnapshot _registrySnapshot = new();
    public GameLauncherService(
        ILocalSettingsService localSettingsService,
        IGameConfigService gameConfigService,
        ControlPanelViewModel controlPanelModel,
        IScreenshotService screenshotService,
        IAuthTicketService authTicketService,
        AccountManager accountManager,
        GameServerConfigurationService gameServerConfigurationService)
    {
        _localSettingsService = localSettingsService;
        _gameConfigService = gameConfigService;
        _controlPanelModel = controlPanelModel;
        _screenshotService = screenshotService;
        _authTicketService = authTicketService;
        _accountManager = accountManager;
        _gameServerConfigurationService = gameServerConfigurationService;
    }
}