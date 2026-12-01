# MIL CI recovery dependency audit

Baseline `main` is `26cfcd49a83a143f1f605058f731318aed76d3f7`. The frozen frontend lockfile produced nine reports during this audit. The baseline production-only audit returned zero. All listed paths enter through direct development dependencies. Advisory counts are package–advisory pairs, so one advisory may be counted for two packages.

| Affected package and lock version | Relationship and scope | Severity and advisory | First patched version | Applied version and compatibility |
|---|---|---|---|---|
| `vitest@4.1.10` | Direct development tool | Moderate [GHSA-82fw-gwwq-j7x9](https://github.com/advisories/GHSA-82fw-gwwq-j7x9) | 4.1.11 | 4.1.12 with matching coverage package, same patch line |
| `@vitest/mocker@4.1.10` | Transitive development via Vitest | Moderate [GHSA-82fw-gwwq-j7x9](https://github.com/advisories/GHSA-82fw-gwwq-j7x9) | 4.1.11 | 4.1.12 from Vitest |
| `source-map-js@1.2.1` | Transitive development via Vite → PostCSS and coverage → magicast | High [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) | 1.2.2 | 1.2.2 override, same patch line |
| `vite@6.4.3` | Direct development and build tool | Moderate [GHSA-698v-4r3x-3vcv](https://github.com/advisories/GHSA-698v-4r3x-3vcv) | 6.4.4 | 6.4.5, same patch line |
| `vite@6.4.3` | Direct development and build tool | Moderate [GHSA-r825-w8mm-5pxw](https://github.com/advisories/GHSA-r825-w8mm-5pxw) | 6.4.4 | 6.4.5, same patch line |
| `vite@6.4.3` | Direct development and build tool | High [GHSA-587h-7wmj-h5pm](https://github.com/advisories/GHSA-587h-7wmj-h5pm) | 6.4.4 | 6.4.5, same patch line |
| `vite@6.4.3` | Direct development and build tool | Low [GHSA-9jrq-w75r-8gcw](https://github.com/advisories/GHSA-9jrq-w75r-8gcw) | 6.4.4 | 6.4.5, same patch line |
| `vite@6.4.3` | Direct development and build tool | Moderate [GHSA-rq7h-c2jc-7f22](https://github.com/advisories/GHSA-rq7h-c2jc-7f22) | 6.4.4 | 6.4.5, same patch line |
| `@vitest/mocker@4.1.10` | Transitive development via Vitest | Moderate [GHSA-qxg6-89mg-rqv8](https://github.com/advisories/GHSA-qxg6-89mg-rqv8) | 4.1.12 | 4.1.12 from Vitest |

The patch versions and lockfile match the dependency-only files previously tested at `823322ed49a13d737f155007be8005b288c99b1a`. Vite 6.4.5 also avoids the prior review finding specific to 6.4.4. The accompanying lockfile refresh covers the affected build/test dependency graph and platform-specific Rollup variants. The direct browser runtime dependency declarations are unchanged.

The repaired lockfile produced zero findings in the full npm audit and the unchanged high-severity gate. The prior picomatch advisory did not appear in either audit during this run. The repaired lockfile still contains picomatch 4.0.7, so the clean audit does not establish a picomatch patch. An audit is a point-in-time result based on registry metadata.
