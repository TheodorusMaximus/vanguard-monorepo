# vanguard

Mapbox GL requires a secret access token which lives in `~/.netrc`.  Without this access
token, the pod for Mapbox GL will not download / install.

See instructions here: https://docs.mapbox.com/ios/maps/guides/install/

Build Notes:
There's a nasty build error with Xode 14.3.1.  Please see the SO post for the solution: https://stackoverflow.com/questions/76108478/build-issue-with-xcode-14-3-while-archive-for-release-an-ipa-iosflutter

```flutter build ipa```