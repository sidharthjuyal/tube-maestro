---
title: Tube Maestro privacy policy
---

# Tube Maestro privacy policy

Last updated: 1 December 2026

Tube Maestro (toolkit: yt-hands) is a personal tool that its owner runs on their own computer to
manage their own YouTube channel. It uses **YouTube API Services**.

By using it you are also bound by the [YouTube Terms of Service](https://www.youtube.com/t/terms).
Google's handling of data is described in the
[Google Privacy Policy](https://policies.google.com/privacy).

## What it accesses

With your permission through Google sign-in:

- your channel, videos and playlists, including private and unlisted ones;
- your YouTube Analytics reports (no revenue data);
- public information about other channels and videos that you search for.

Access is read-only unless you separately grant write access. With it, the tool can change your
channel's videos, playlists and settings, and only applies a change that you confirmed or
pre-approved. It never deletes videos or playlists.

## Where data is kept

- Sign-in tokens are kept in your operating system's credential store.
- Settings, a record of changes and pending changes are kept in files on your computer.
- The developer runs no server and receives none of your data.
- There is no tracking, advertising or telemetry.

## Who data is shared with

The tool sends requests to Google. If you use it through Claude, an AI assistant made by Anthropic,
the results that the tool returns become part of your conversation and are sent to Anthropic, under
[Anthropic's privacy policy](https://www.anthropic.com/legal/privacy). Data is not sold or shared
with anyone else.

Use of information received from Google APIs follows the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including its Limited Use requirements.

## Removing access and data

- Revoke access at any time in
  [your Google Account permissions](https://security.google.com/settings/security/permissions).
- Delete the stored token with the `logout` command.
- Delete the tool's local data by removing its folder (`.yt-hands` in your home folder).

## Contact

Open an issue at <https://github.com/sidharthjuyal/tube-maestro/issues>.
