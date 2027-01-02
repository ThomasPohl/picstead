# Roadmap

These features are planned, but not built yet. The order is a proposal and can change. Each one comes as its own pull request and is removed from this list with it. The [rules that the code relies on](architecture.md#rules-that-the-code-relies-on) apply to all of them.

## 1. Meter readings for home automation

Meter readings are to be passed on to a home automation system. To be decided: whether Picstead sends them, for example through MQTT, or the other system fetches them.

## Smaller gaps

- Take over descriptions when importing, and albums for photos that are there already.
- Show videos in albums that are shared by link. So far, guests only see photos.

## A face through the years

Picstead is to show how somebody has changed: the face of one person from the oldest to the newest photo, one after the other.

- Faces are aligned at the eyes and have the same size, so that only the face changes and not the picture around it. The nightly run finds these points already, but does not keep them yet.
- For each stretch of time, one sharp face that looks at the camera is chosen. The choice can be corrected.
- Possibly, one face turns smoothly into the next (morphing). To be decided: whether the browser calculates this, and whether it can be saved as a video.
- It only uses photos that the viewer may see, and photos with a certain date.
