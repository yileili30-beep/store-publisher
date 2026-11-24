# -*- coding: utf-8 -*-
"""家族适配层：在 app-publish-hub 底座之上，提供家族专属能力。

- apps:        家族 App 注册表（仅公开标识 appId 等，凭证一律走 ~/.store-publisher/.env）
- env_bridge:  .env → hub 的 config/credentials.json 桥接
- dist_scan:   家族仓 dist/android 产物扫描（包名/versionCode/ABI）
- guard:       versionCode 全渠道守卫（提审前校验 > 线上最大）
"""
