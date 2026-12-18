---
title: "{{ _('Download Jellyfin Clients') }}"
---

## 💾 {{ _('Download Jellyfin Clients') }}

{{ _('Jellyfin has many clients from which you can view our media!') }}

|||
### 📺 {{ _('Watch Anywhere') }}

{{ _('Jellyfin works almost everywhere — install the app on your favourite devices:') }}

- 📱 **{{ _('Mobile') }}**: {{ _('iOS & Android phones/tablets') }}
- 🖥️ **{{ _('Desktop') }}**: {{ _('Windows, macOS, Linux') }}
- 📺 **{{ _('Smart TVs & Streaming Devices') }}**: {{ _('Apple TV, Fire TV, Roku, Chromecast, Android TV') }}
- 🎮 **{{ _('Consoles') }}**: {{ _('PlayStation & Xbox') }}
- 🌐 **{{ _('Web App') }}**: {{ _('Watch instantly in your browser') }}
|||

{{ widget:download_links
   android="https://play.google.com/store/apps/details?id=org.jellyfin.mobile"
   ios="https://apps.apple.com/us/app/jellyfin-mobile/id1480192618?mt=8"
   windows="https://github.com/jellyfin/jellyfin-media-player/releases"
   macos="https://github.com/jellyfin/jellyfin-media-player/releases"
   linux="https://github.com/jellyfin/jellyfin-media-player/releases"
   tv="https://play.google.com/store/apps/details?id=org.jellyfin.androidtv"
   roku="https://channelstore.roku.com/details/592369/jellyfin"
   web="external_url" }}