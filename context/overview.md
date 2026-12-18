# Andaaz Se: frontend overview

Andaaz Se turns an audio recording of someone cooking and talking into a written recipe a first-timer can follow. This document lists what the frontend contains after login, and the endpoints it expects from the backend.

## Frontend elements

### App shell

- Top bar with the app name, the user's name and sign-out.
- Three tabs: **My recipes**, **Other recipes**, **Upload**.
- Signed-out users are sent to the login page.

### My recipes

- A card per recipe with title, date and status.
- Cards still being processed refresh on their own.
- Tapping a card opens the recipe page.
- An empty state with a button to upload the first recording.

### Other recipes

- Public recipes from other users, newest first.
- Each card shows the title and the author's name.
- Opens as read-only, without the original recording.

### Upload

- Audio file picker and a title field.
- A progress bar during upload.
- On success, the new recipe appears under My recipes as "processing".

### Recipe page

- Title, status and date.
- Ingredients with quantities.
- Steps in order, each with a play button that jumps the audio to that moment.
- The original recording, for the owner only.
- A notes section for tips and warnings that are not steps.
- Highlights on anything uncertain.

### Questions panel

- Appears on the recipe page when the recipe has open questions.
- One short question per gap, answered by typing or "Not sure".
- Each answer updates the recipe and clears its highlight.
- A Finalise button.

### Recipe actions

- Edit by hand.
- Make public or private.
- Share or print.
- Delete, with a confirmation.

### Common states

- Loading, empty and error (with retry) on every screen.
- A layout that works on a phone.

## Endpoints to keep in mind

These are the calls the frontend expects. Names, paths and payloads are placeholders and can change as the backend takes shape.

| Purpose | Likely call |
|---|---|
| Sign up, sign in, sign out | Auth provider (Cognito) |
| Start an upload and get an upload link | `POST /recipes` |
| List my recipes | `GET /recipes` |
| List public recipes | `GET /recipes/public` |
| Get one recipe, including its status | `GET /recipes/{id}` |
| Answer a question | `POST /recipes/{id}/answers` |
| Update a recipe (edit, finalise, visibility) | `PATCH /recipes/{id}` |
| Delete a recipe | `DELETE /recipes/{id}` |

Notes for whoever builds the backend:

- The audio file goes straight to storage through the upload link, not through the API.
- The frontend only needs a recipe's `status` to show progress; the status names are up to the backend.
- A retry for failed recipes can be its own call or part of the update call.
