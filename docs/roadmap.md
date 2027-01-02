# Roadmap

These features are planned, but not built yet. The order is a proposal and can change. Each one comes as its own pull request and is removed from this list with it. The [rules that the code relies on](architecture.md#rules-that-the-code-relies-on) apply to all of them.

## 1. Slideshow

Albums, trips and search results are to play by themselves in full screen, also on a tablet or television with a browser. Videos play to their end, and the screen stays on.

## 2. Notifications on the phone

Administrators are to hear about it if the run fails or a backup is too old. Whoever wants to also gets a hint at “On this day”.

- Each user switches notifications on for each device, and chooses the kinds.
- Notifications pass through the service of the maker of the browser. They therefore contain no names, places or photos.
- On the iPhone, this only works if Picstead was added to the Home Screen.

## 3. Sharing an album through a link

Somebody without an account is to see one album, and nothing else.

- A link expires, can be withdrawn at any time, and can have a password.
- Shared photos contain no place and no other metadata, unless this is chosen.
- It is switched off until the configuration allows it. It only helps outside the home network if Picstead can be reached from there, which everybody has to decide for their own installation.
- To be decided: who may share, and whether photos can be downloaded.

## 4. Review of the year as a PDF

Picstead is to suggest the best photos of a year from favorites and trips. The suggestion can be changed and saved as a PDF, for example for a photo book.

- To be decided: size of the pages, and whether the app or the nightly run creates the file. The license of a library for this must fit, see [licenses.md](licenses.md).

## 5. Meter readings for home automation

Meter readings are to be passed on to a home automation system. To be decided: whether Picstead sends them, for example through MQTT, or the other system fetches them.

## Smaller gaps

- Take over descriptions when importing, and albums for photos that are there already.

## A face through the years

Picstead is to show how somebody has changed: the face of one person from the oldest to the newest photo, one after the other.

- Faces are aligned at the eyes and have the same size, so that only the face changes and not the picture around it. The nightly run finds these points already, but does not keep them yet.
- For each stretch of time, one sharp face that looks at the camera is chosen. The choice can be corrected.
- Possibly, one face turns smoothly into the next (morphing). To be decided: whether the browser calculates this, and whether it can be saved as a video.
- It only uses photos that the viewer may see, and photos with a certain date.
