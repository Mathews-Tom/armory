# Design provenance

The design was informed by a static review of [DemoDay at `fe8ef3153c8e896bc83548e0cec65cf63dea61d0`](https://github.com/mrieck/demoday-claude-plugin/tree/fe8ef3153c8e896bc83548e0cec65cf63dea61d0), an MIT-licensed project by Mark Rieck. The idea retained was to separate exploration from the take. No upstream code, wording, schemas, commands, templates, assets or dependencies were vendored.

The Armory pilot independently exercised the local `usage-audit` review interface with synthetic data through a fresh browser session. This package uses an original shot-list contract and runner with visible before/after assertions, a rehearsal bound to the shot-list bytes and local evidence. The scope is an authorized HTTP loopback app and a captioned MP4. It does not implement a cloud media pipeline, native or terminal recording, a browser-extension capture layer, or an authored-video renderer.
