# 📷 Photo Gig Manager

A desktop GUI app for photographers to automate Dropbox folder creation and 
photographer invite management for photo gigs.

## Features
- Add photographers (name + Dropbox email)
- Add event names
- Define subfolders (RAW, Edited, Delivered, etc.)
- Preview folder structure before creating
- Creates Dropbox folders and sends share invites automatically

## Requirements
- Python 3.8+
- Dropbox account with a Developer App token

## Installation
pip install dropbox

## Setup
1. Run `python photo_gig_manager.py`
2. Go to the **Settings** tab
3. Paste your Dropbox access token and click **Save Token**
4. You only need to do this once — the token is saved locally to `config.json`

## Getting a Dropbox Token
1. Go to [dropbox.com/developers/apps](https://www.dropbox.com/developers/apps)
2. Create app → Scoped Access → Full Dropbox
3. Under Permissions enable: `files.content.write`, `files.content.read`, `sharing.write`
4. Under Settings → OAuth 2 → Generated Access Token → click Generate