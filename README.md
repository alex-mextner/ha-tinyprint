# ha-tinyprint: archived Odroid worktrees

Private recovery snapshots captured on 2026-12-05. These snapshots do not indicate merge or deployment.

Original project: https://github.com/alex-mextner/ha-tinyprint

Source bytes are stored once under `payload/`; each source manifest records the exact original path, POSIX/Git mode, SHA256, source signatures, raw metadata, and every index stage. Symlinks are typed records and are never followed.

| Original branch | Source snapshot | Original HEAD |
|---|---|---|
| `fix/6-installer-security` | [manifest](sources/730c3cdb9617/manifest.json) | `de86ba95bbe62e2ce215f93191ea0b9e21ded27b` |
| `feat/bridge-transport` | [manifest](sources/39611c114a6a/manifest.json) | `87a4486ac28e29516a018fbf6939e838a07f285d` |
| `fix/4-studio-review` | [manifest](sources/9287e99e7277/manifest.json) | `fa22083184368993c6015310ec49e57d08b63293` |
| `fix/4-final-cancel` | [manifest](sources/560b274d3f4b/manifest.json) | `5f99efedb9decb4142ce46eaba72023f877f1b09` |

## Cleanup receipt

Four preserved backup worktree copies and their four copied registration directories were removed on 2026-12-05 after exact byte readback, live remote-ref verification, process/mapping/mount checks and explicit manifest review. The original primary checkout and shared Git object store were retained. [Complete cleanup proof](audit/cleanup-summary.json) and [per-path removal receipt](audit/verified-removal-ha-tinyprint-execute.json).
