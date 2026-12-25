# Panel 1.0.1 operation matrix

See [setup and safety requirements](README.md). **Selectable** and **Confirm**
are implemented in the preview. All other rows are blocked before dispatch.
The fixture ID is the API section and action together. Permission hints are
starting points for scoped keys; panel roles, server membership and the specific
payload can impose further checks. Status codes come from the reference export.
The [live test](live.py) covers a subset; the remaining rows have fixture evidence only.

## Application · 85 routes

Action | Request | Permission | Success | Preview | Upstream ID
---|---|---|---|---|---
`node.list` | `GET /api/application/nodes` | node read | 200 | Selectable | `application.nodes`
`node.create` | `POST /api/application/nodes` | node write | 201 | Selectable | `node.store`
`node.get` | `GET /api/application/nodes/{node}` | node read | 200 | Selectable | `application.nodes.view`
`node.update` | `PATCH /api/application/nodes/{node}` | node write | 200 | Selectable | `node.update`
`node.delete` | `DELETE /api/application/nodes/{node}` | node write | 204 | Confirm | `node.delete`
`node.listDeployable` | `GET /api/application/nodes/deployable` | node read | 200 | Selectable | `nodes.nodeDeployment`
`node.configuration` | `GET /api/application/nodes/{node}/configuration` | node read | 200 | May return the Wings daemon token | `nodes.nodeConfiguration`
`allocation.list` | `GET /api/application/nodes/{node}/allocations` | allocation read | 200 | Selectable | `application.allocations`
`allocation.create` | `POST /api/application/nodes/{node}/allocations` | allocation write | 204 | Selectable | `allocation.store`
`allocation.delete` | `DELETE /api/application/nodes/{node}/allocations/{allocation}` | allocation write | 204 | Confirm | `application.allocations.view`
`server.list` | `GET /api/application/servers` | server read | 200 | Selectable | `application.servers`
`server.create` | `POST /api/application/servers` | server write | 201 | Selectable | `server.store`
`server.get` | `GET /api/application/servers/{server}` | server read | 200 | Selectable | `application.servers.view`
`server.delete` | `DELETE /api/application/servers/{server}` | server write | 204 | Confirm | `application.servers.server.delete_30`
`server.forceDelete` | `DELETE /api/application/servers/{server}/{force}` | server write | 204 | Confirm | `application.servers.server.delete_31`
`server.getByExternalId` | `GET /api/application/servers/external/{external_id}` | server read | 200 | Selectable | `application.servers.external`
`server.updateDetails` | `PATCH /api/application/servers/{server}/details` | server write | 200 | Confirm | `application.servers.details`
`server.updateBuild` | `PATCH /api/application/servers/{server}/build` | server write | 200 | Confirm | `application.servers.build`
`server.updateStartup` | `PATCH /api/application/servers/{server}/startup` | server write | 200 | Confirm | `application.servers.startup`
`server.suspend` | `POST /api/application/servers/{server}/suspend` | server write | 204 | Confirm | `application.servers.suspend`
`server.unsuspend` | `POST /api/application/servers/{server}/unsuspend` | server write | 204 | Confirm | `application.servers.unsuspend`
`server.reinstall` | `POST /api/application/servers/{server}/reinstall` | server write | 204 | Confirm | `application.servers.reinstall`
`server.transfer` | `POST /api/application/servers/{server}/transfer` | server write | 204 | Confirm | `application.servers.transfer`
`server.cancelTransfer` | `POST /api/application/servers/{server}/transfer/cancel` | server write | 204 | Confirm | `application.servers.transfer.cancel`
`user.list` | `GET /api/application/users` | user read | 200 | Selectable | `application.users`
`user.create` | `POST /api/application/users` | user write | 201 | Selectable | `user.store`
`user.get` | `GET /api/application/users/{user}` | user read | 200 | Selectable | `application.users.view`
`user.update` | `PATCH /api/application/users/{user}` | user write | 200 | Confirm | `user.update`
`user.delete` | `DELETE /api/application/users/{user}` | user write | 204 | Confirm | `user.delete`
`user.getByExternalId` | `GET /api/application/users/external/{externalId}` | user read | 200 | Selectable | `application.users.external`
`user.assignRoles` | `PATCH /api/application/users/{user}/roles/assign` | user write | 200 | Confirm | `user.assignRoles`
`user.removeRoles` | `PATCH /api/application/users/{user}/roles/remove` | user write | 200 | Confirm | `user.removeRoles`
`role.list` | `GET /api/application/roles` | role read | 200 | Selectable | `application.roles`
`role.create` | `POST /api/application/roles` | role write | 201 | Confirm | `role.store`
`role.get` | `GET /api/application/roles/{role}` | role read | 200 | Selectable | `application.roles.view`
`role.update` | `PATCH /api/application/roles/{role}` | role write | 200 | Confirm | `role.update`
`role.delete` | `DELETE /api/application/roles/{role}` | role write | 204 | Confirm | `role.delete`
`egg.list` | `GET /api/application/eggs` | egg read | 200 | Selectable | `application.eggs.eggs`
`egg.get` | `GET /api/application/eggs/{egg}` | egg read | 200 | Selectable | `application.eggs.eggs.view`
`egg.delete` | `DELETE /api/application/eggs/{egg}` | egg write | 204 | Confirm | `application.eggs.eggs.delete`
`egg.deleteByUuid` | `DELETE /api/application/eggs/uuid/{egg}` | egg write | 204 | Confirm | `application.eggs.eggs.delete.uuid`
`egg.export` | `GET /api/application/eggs/{egg}/export` | egg read | 200 | Selectable | `application.eggs.eggs.export`
`egg.import` | `POST /api/application/eggs/import` | egg write | 201 | Confirm | `application.eggs.eggs.import`
`database.list` | `GET /api/application/servers/{server}/databases` | server_database read | 200 | Selectable | `application.servers.databases`
`database.create` | `POST /api/application/servers/{server}/databases` | server_database write | 201 | Selectable | `database.store`
`database.get` | `GET /api/application/servers/{server}/databases/{database}` | server_database read | 200 | Selectable | `application.servers.databases.view`
`database.delete` | `DELETE /api/application/servers/{server}/databases/{database}` | server_database write | 204 | Confirm | `database.delete`
`database.resetPassword` | `POST /api/application/servers/{server}/databases/{database}/reset-password` | server_database write | 204 | Confirm | `database.resetPassword`
`host.list` | `GET /api/application/database-hosts` | database_host read | 200 | Selectable | `application.databasehosts`
`host.create` | `POST /api/application/database-hosts` | database_host write | 201 | Selectable | `databaseHost.store`
`host.get` | `GET /api/application/database-hosts/{databaseHost}` | database_host read | 200 | Selectable | `application.databasehosts.view`
`host.update` | `PATCH /api/application/database-hosts/{databaseHost}` | database_host write | 200 | Confirm | `databaseHost.update`
`host.delete` | `DELETE /api/application/database-hosts/{databaseHost}` | database_host write | 204 | Confirm | `databaseHost.delete`
`mount.list` | `GET /api/application/mounts` | mount read | 200 | Selectable | `application.mounts`
`mount.create` | `POST /api/application/mounts` | mount write | 201 | Selectable | `mount.store`
`mount.get` | `GET /api/application/mounts/{mount}` | mount read | 200 | Selectable | `application.mounts.view`
`mount.update` | `PATCH /api/application/mounts/{mount}` | mount write | 200 | Selectable | `mount.update`
`mount.delete` | `DELETE /api/application/mounts/{mount}` | mount write | 204 | Confirm | `mount.delete`
`mount.listEggs` | `GET /api/application/mounts/{mount}/eggs` | mount read | 200 | Selectable | `mount.getEggs`
`mount.addEggs` | `POST /api/application/mounts/{mount}/eggs` | mount write | 200 | Confirm | `application.mounts.eggs`
`mount.listNodes` | `GET /api/application/mounts/{mount}/nodes` | mount read | 200 | Selectable | `mount.getNodes`
`mount.addNodes` | `POST /api/application/mounts/{mount}/nodes` | mount write | 200 | Confirm | `application.mounts.nodes`
`mount.listServers` | `GET /api/application/mounts/{mount}/servers` | mount read | 200 | Selectable | `mount.getServers`
`mount.addServers` | `POST /api/application/mounts/{mount}/servers` | mount write | 200 | Confirm | `application.mounts.servers`
`mount.removeEgg` | `DELETE /api/application/mounts/{mount}/eggs/{egg_id}` | mount write | 204 | Confirm | `mount.deleteEgg`
`mount.removeNode` | `DELETE /api/application/mounts/{mount}/nodes/{node_id}` | mount write | 204 | Confirm | `mount.deleteNode`
`mount.removeServer` | `DELETE /api/application/mounts/{mount}/servers/{server_id}` | mount write | 204 | Confirm | `mount.deleteServer`
`plugin.list` | `GET /api/application/plugins` | plugin read | 200 | Selectable | `application.plugins`
`plugin.get` | `GET /api/application/plugins/{plugin}` | plugin read | 200 | Selectable | `application.plugins.view`
`plugin.importFile` | `POST /api/application/plugins/import/file` | plugin write | 201 | Confirm | `plugin.importFile`
`plugin.importUrl` | `POST /api/application/plugins/import/url` | plugin write | 201 | Confirm | `plugin.importUrl`
`plugin.configureHub` | `PUT /api/application/plugins/hub` | plugin write | 204 | Requires a Hub secret | `plugin.hub`
`plugin.install` | `POST /api/application/plugins/{plugin}/install` | plugin write | 200 | Confirm | `plugin.install`
`plugin.uninstall` | `POST /api/application/plugins/{plugin}/uninstall` | plugin write | 200 | Confirm | `plugin.uninstall`
`plugin.update` | `POST /api/application/plugins/{plugin}/update` | plugin write | 200 | Confirm | `plugin.update`
`plugin.enable` | `POST /api/application/plugins/{plugin}/enable` | plugin write | 200 | Confirm | `plugin.enable`
`plugin.disable` | `POST /api/application/plugins/{plugin}/disable` | plugin write | 200 | Confirm | `plugin.disable`
`webhook.list` | `GET /api/application/webhooks` | webhook read | 200 | May return private delivery headers or endpoint secrets | `application.webhooks`
`webhook.create` | `POST /api/application/webhooks` | webhook write | 201 | Confirm | `webhook.store`
`webhook.get` | `GET /api/application/webhooks/{webhook}` | webhook read | 200 | May return private delivery headers or endpoint secrets | `application.webhooks.view`
`webhook.update` | `PATCH /api/application/webhooks/{webhook}` | webhook write | 200 | May return private delivery headers or endpoint secrets | `webhook.update`
`webhook.delete` | `DELETE /api/application/webhooks/{webhook}` | webhook write | 204 | Confirm | `webhook.delete`
`webhook.test` | `POST /api/application/webhooks/{webhook}/test` | webhook write | 202 | May return private delivery headers or endpoint secrets | `webhook.test`
`webhook.listTypes` | `GET /api/application/webhooks/types` | webhook read | 200 | Selectable | `application.webhooks.types`
`webhook.listEvents` | `GET /api/application/webhooks/events` | webhook read | 200 | Selectable | `application.webhooks.events`

## Client · 69 routes

Action | Request | Permission | Success | Preview | Upstream ID
---|---|---|---|---|---
`account.get` | `GET /api/client/account` | Account | 200 | Selectable | `api:client.account`
`account.activity` | `GET /api/client/account/activity` | Account | 200 | Selectable | `api:client.account.activity`
`account.changeUsername` | `PUT /api/client/account/username` | Account | 204 | Requires current password | `api:client.account.update-username`
`account.changeEmail` | `PUT /api/client/account/email` | Account | 204 | Requires current password | `api:client.account.update-email`
`account.changePassword` | `PUT /api/client/account/password` | Account | 204 | Requires current password | `api:client.account.update-password`
`server.list` | `GET /api/client` | Server access | 200 | Selectable | `api:client.index`
`server.get` | `GET /api/client/servers/{server}` | Server access | 200 | Selectable | `api:client:server.view`
`server.getResources` | `GET /api/client/servers/{server}/resources` | Server access | 200 | Selectable | `api:client:server.resources`
`server.activity` | `GET /api/client/servers/{server}/activity` | activity.read | 200 | Selectable | `api:client:server.activity`
`server.websocket` | `GET /api/client/servers/{server}/websocket` | websocket.connect | 200 | Returns a WebSocket token | `api:client:server.ws`
`server.power` | `POST /api/client/servers/{server}/power` | control.start / stop / restart (by signal) | 204 | Confirm | `power.index`
`server.sendCommand` | `POST /api/client/servers/{server}/command` | control.console | 204 | Confirm | `command.index`
`backup.list` | `GET /api/client/servers/{server}/backups` | backup.read | 200 | Selectable | `backup.index`
`backup.create` | `POST /api/client/servers/{server}/backups` | backup.create | 200 | Selectable | `backup.store`
`backup.get` | `GET /api/client/servers/{server}/backups/{backup}` | backup.read | 200 | Selectable | `backup.view`
`backup.delete` | `DELETE /api/client/servers/{server}/backups/{backup}` | backup.delete | 204 | Confirm | `backup.delete`
`backup.download` | `GET /api/client/servers/{server}/backups/{backup}/download` | backup.download | 200 | Returns a signed URL | `backup.download`
`backup.rename` | `PUT /api/client/servers/{server}/backups/{backup}/rename` | backup.delete | 200 | Selectable | `backup.rename`
`backup.toggleLock` | `POST /api/client/servers/{server}/backups/{backup}/lock` | backup.delete | 200 | Confirm | `backup.toggleLock`
`backup.restore` | `POST /api/client/servers/{server}/backups/{backup}/restore` | backup.restore | 204 | Confirm | `backup.restore`
`file.list` | `GET /api/client/servers/{server}/files/list` | file.read | 200 | Selectable | `api:client:server.files.list`
`file.readText` | `GET /api/client/servers/{server}/files/contents` | file.read-content | 200 | Selectable | `api:client:server.files.contents`
`file.download` | `GET /api/client/servers/{server}/files/download` | file.read-content | 200 | Returns a signed URL | `api:client:server.files.download`
`file.upload` | `GET /api/client/servers/{server}/files/upload` | file.create | 200 | Returns a signed URL | `api:client:server.files.upload`
`file.rename` | `PUT /api/client/servers/{server}/files/rename` | file.update | 204 | Confirm | `api:client:server.files.rename`
`file.copy` | `POST /api/client/servers/{server}/files/copy` | file.create | 204 | Confirm | `api:client:server.files.copy`
`file.writeText` | `POST /api/client/servers/{server}/files/write` | file.create | 204 | Confirm | `api:client:server.files.write`
`file.compress` | `POST /api/client/servers/{server}/files/compress` | file.archive | 200 | Confirm | `api:client:server.files.compress`
`file.decompress` | `POST /api/client/servers/{server}/files/decompress` | file.create | 204 | Confirm | `api:client:server.files.decompress`
`file.delete` | `POST /api/client/servers/{server}/files/delete` | file.delete | 204 | Confirm | `api:client:server.files.delete`
`file.createFolder` | `POST /api/client/servers/{server}/files/create-folder` | file.create | 204 | Confirm | `api:client:server.files.create-folder`
`file.changeMode` | `POST /api/client/servers/{server}/files/chmod` | file.update | 204 | Confirm | `api:client:server.files.chmod`
`file.pull` | `POST /api/client/servers/{server}/files/pull` | file.create | 204 | Confirm | `api:client:server.files.pull`
`schedule.list` | `GET /api/client/servers/{server}/schedules` | schedule.read | 200 | Selectable | `schedule.index`
`schedule.create` | `POST /api/client/servers/{server}/schedules` | schedule.create | 200 | Selectable | `schedule.store`
`schedule.get` | `GET /api/client/servers/{server}/schedules/{schedule}` | schedule.read | 200 | Selectable | `schedule.view`
`schedule.update` | `POST /api/client/servers/{server}/schedules/{schedule}` | schedule.update | 200 | Selectable | `schedule.update`
`schedule.delete` | `DELETE /api/client/servers/{server}/schedules/{schedule}` | schedule.delete | 204 | Confirm | `schedule.delete`
`schedule.execute` | `POST /api/client/servers/{server}/schedules/{schedule}/execute` | schedule.update | 202 | Confirm | `schedule.execute`
`task.create` | `POST /api/client/servers/{server}/schedules/{schedule}/tasks` | schedule.update | 200 | Confirm | `scheduleTask.store`
`task.update` | `POST /api/client/servers/{server}/schedules/{schedule}/tasks/{task}` | schedule.update | 200 | Confirm | `scheduleTask.update`
`task.delete` | `DELETE /api/client/servers/{server}/schedules/{schedule}/tasks/{task}` | schedule.delete | 204 | Confirm | `scheduleTask.delete`
`allocation.list` | `GET /api/client/servers/{server}/network/allocations` | allocation.read | 200 | Selectable | `networkAllocation.index`
`allocation.create` | `POST /api/client/servers/{server}/network/allocations` | allocation.create | 200 | Selectable | `networkAllocation.store`
`allocation.updateNotes` | `POST /api/client/servers/{server}/network/allocations/{allocation}` | allocation.update | 200 | Selectable | `networkAllocation.update`
`allocation.delete` | `DELETE /api/client/servers/{server}/network/allocations/{allocation}` | allocation.delete | 204 | Confirm | `networkAllocation.delete`
`allocation.setPrimary` | `POST /api/client/servers/{server}/network/allocations/{allocation}/primary` | allocation.update | 200 | Confirm | `networkAllocation.setPrimary`
`database.list` | `GET /api/client/servers/{server}/databases` | database.read | 200 | Selectable | `database.index`
`database.create` | `POST /api/client/servers/{server}/databases` | database.create | 200 | Includes the generated password | `database.store`
`database.delete` | `DELETE /api/client/servers/{server}/databases/{database}` | database.delete | 204 | Confirm | `database.delete`
`database.rotatePassword` | `POST /api/client/servers/{server}/databases/{database}/rotate-password` | database.update | 200 | Includes the generated password | `database.rotatePassword`
`subuser.list` | `GET /api/client/servers/{server}/users` | user.read | 200 | Selectable | `subuser.index`
`subuser.create` | `POST /api/client/servers/{server}/users` | user.create | 200 | Confirm | `subuser.store`
`subuser.get` | `GET /api/client/servers/{server}/users/{user}` | user.read | 200 | Selectable | `subuser.view`
`subuser.update` | `POST /api/client/servers/{server}/users/{user}` | user.update | 200 | Confirm | `subuser.update`
`subuser.delete` | `DELETE /api/client/servers/{server}/users/{user}` | user.delete | 204 | Confirm | `subuser.delete`
`permission.list` | `GET /api/client/permissions` | Account | 200 | Selectable | `client.permissions`
`startup.listVariables` | `GET /api/client/servers/{server}/startup` | startup.read | 200 | Selectable | `startup.index`
`startup.updateVariable` | `PUT /api/client/servers/{server}/startup/variable` | startup.update | 200 | Confirm | `startup.update`
`settings.rename` | `POST /api/client/servers/{server}/settings/rename` | settings.rename | 204 | Confirm | `settings.rename`
`settings.setDescription` | `POST /api/client/servers/{server}/settings/description` | settings.description | 204 | Confirm | `settings.description`
`settings.reinstall` | `POST /api/client/servers/{server}/settings/reinstall` | settings.reinstall | 202 | Confirm | `settings.reinstall`
`settings.setDockerImage` | `PUT /api/client/servers/{server}/settings/docker-image` | startup.docker-image | 204 | Confirm | `settings.dockerImage`
`apiKey.list` | `GET /api/client/account/api-keys` | Account | 200 | Selectable | `apiKey.index`
`apiKey.create` | `POST /api/client/account/api-keys` | Account | 200 | Returns a new secret token | `apiKey.store`
`apiKey.delete` | `DELETE /api/client/account/api-keys/{identifier}` | Account | 204 | Confirm | `apiKey.delete`
`sshKey.list` | `GET /api/client/account/ssh-keys` | Account | 200 | Selectable | `sSHKey.index`
`sshKey.create` | `POST /api/client/account/ssh-keys` | Account | 200 | Confirm | `sSHKey.store`
`sshKey.delete` | `DELETE /api/client/account/ssh-keys/{fingerprint}` | Account | 204 | Confirm | `sSHKey.delete`
