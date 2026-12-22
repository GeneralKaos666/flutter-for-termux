# Flutter 3.50.4 upstream hotfix notes

Upstream source: https://raw.githubusercontent.com/flutter/flutter/3.50.4/CHANGELOG.md

Imported: 2026-12-22 by `scripts/ci/vendor_upstream_notes.py`.

- [flutter/194406](https://github.com/flutter/flutter/issues/194406) When Flutter UI is drawn over a platform view with HCPP enabled on Android (Impeller Vulkan), GPU memory grows every frame until the app goes to the background.
- [flutter/197031](https://github.com/flutter/flutter/issues/197031) When running interactive `flutter pub` commands that prompt on stdin (such as `flutter pub cache clean`) on Linux, macOS, and Windows, the command prints the prompt and hangs indefinitely.
- [flutter/198472](https://github.com/flutter/flutter/issues/198472) When running local web or VM service debugging tools on any platform, `dwds`, `dds`, `devtools_shared`, and `sse` do not enforce `Host`, `Origin`, and `Sec-Fetch-Site` header validation.
- [flutter/198772](https://github.com/flutter/flutter/pull/198772) Update Dart to [3.14.4](https://github.com/dart-lang/sdk/blob/3.14.4/CHANGELOG.md#3144).
