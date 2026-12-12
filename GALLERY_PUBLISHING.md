# Publish selected artworks to Black Canvas Gallery

Use this workflow for owner-approved additions to the public gallery. The endpoint adds selected artwork without changing gallery settings, replacing existing images, or changing existing artwork IDs. A retry with identical image bytes reuses the existing record.

## One-time setup

1. In the existing Render gallery service, confirm the deployed branch and commit. Deploy the publishing change on the public gallery branch after review. The publish endpoint is registered in public-gallery mode.
2. Create a dedicated random secret of at least 32 characters and set it as `BLACKCANVAS_GALLERY_ADD_TOKEN` in Render’s Environment settings. Set the same value in the authorized publishing environment’s secret store. Keep the value out of chat, Git, and command arguments. This token grants the ability to add new public artwork. [Render environment settings](https://render.com/docs/configure-environment-variables)
3. Verify the initial release by publishing only owner-approved pieces. The publisher checks that the pieces are visible in the public gallery and that their images load.

## Approved releases

- From an authorized environment that can reach Image Studio, run `python publish_gallery.py --id 1514 --id 1515` with the approved artwork IDs. Image Studio must be running for this option.
- To publish independently of Image Studio, make the approved gallery release package available to the authorized publishing environment, then use `python publish_gallery.py --package gallery-release.zip --title "Exact title"`. Repeat the title option for each approved work. This option can run in a hosted environment so the desktop can be off.

Keep each release specific to what Jeffrey approves. Gallery publication is separate from Buffer and social media.
