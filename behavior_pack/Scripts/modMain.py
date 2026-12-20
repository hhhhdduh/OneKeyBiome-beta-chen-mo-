# -*- coding: utf-8 -*-
import mod.server.extraServerApi as serverApi
import mod.client.extraClientApi as clientApi
from mod.common.mod import Mod

from v16Config import MOD_NAMESPACE, SERVER_SYSTEM, CLIENT_SYSTEM


@Mod.Binding(name=MOD_NAMESPACE, version='0.10.0')
class OneKeyBiomeV16Mod(object):

    def __init__(self):
        pass

    @Mod.InitServer()
    def serverInit(self):
        serverApi.RegisterSystem(
            MOD_NAMESPACE, SERVER_SYSTEM,
            'Scripts.v16ServerSystem.SeedReplayServerSystem'
        )

    @Mod.InitClient()
    def clientInit(self):
        clientApi.RegisterSystem(
            MOD_NAMESPACE, CLIENT_SYSTEM,
            'Scripts.v16ClientSystem.OneKeyClientSystem'
        )

    @Mod.DestroyServer()
    def serverDestroy(self):
        pass

    @Mod.DestroyClient()
    def clientDestroy(self):
        pass
