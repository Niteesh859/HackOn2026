# Andaaz Se: project overview

Andaaz Se turns an audio recording of someone cooking and talking into a written recipe a first-timer can follow. This document lists what the frontend contains after login, the endpoints it expects from the backend, and how the backend's work is organised.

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

## Backend: how the work is organised

### How to read this section

- This section sorts everything the backend does into a tree.
- Each layer of the tree splits the work using one question, called the basis. The basis is stated at the top of each layer.
- Read top-down: layer 1 gives the two big halves, layer 2 breaks each half into branches.
- Codes like A3 or B2 are just names for branches, so the team can refer to them.
- The tree describes kinds of work, not files or services. Deeper layers will be added as they are designed.

### The tree

```
Backend
├─ A. Clerical work          records, files, permissions, hand-offs
│  ├─ A1. People and permissions
│  ├─ A2. Recipe records
│  ├─ A3. Files
│  ├─ A4. Jobs
│  └─ A5. Questions and answers
│
└─ B. Intelligent work       input: audio    output: recipe file
   ├─ B1. Hearing
   ├─ B2. Understanding
   ├─ B3. Composing
   ├─ B4. Gap finding
   └─ B5. Packaging
```

### Layer 1: clerical or intelligent

Basis: does the work need judgement?

- **A. Clerical work** follows rules. The same input always gives the same result. It checks, stores, fetches, forwards and keeps records.
- **B. Intelligent work** interprets content. It takes audio in and gives a recipe file out.
- Test for any function: if a careful clerk with a rulebook could do it, it belongs in A.

### Layer 2, clerical side

Basis: what is being kept track of?

**A1. People and permissions** (who is asking, and are they allowed to)

- Confirm the login token.
- Confirm the recipe belongs to the user.
- Apply the public or private rule.

**A2. Recipe records** (the recipe as a stored item)

- Create, list mine, list public, get one.
- Edit by hand, finalise, change visibility.
- Delete.

**A3. Files** (the audio and the recipe file in storage)

- Issue an upload link.
- Issue a playback link, for the owner only.
- Remove files when a recipe is deleted.

**A4. Jobs** (the hand-off to the intelligent side, and its progress)

- Notice new audio and start the job.
- Record each status change.
- Record a failure and its reason.
- Retry.
- Receive the recipe file and store it.

**A5. Questions and answers** (the open gaps on a recipe)

- List the open questions on a recipe.
- Save an answer into the recipe line the question points to.
- Mark a question as skipped.

### Layer 2, intelligent side

Basis: what form the content is in. Each branch changes the content from one form to the next. The inside of this box is still to be designed.

- **B1. Hearing:** audio becomes timestamped text with word confidence.
- **B2. Understanding:** text becomes labelled segments.
- **B3. Composing:** labelled segments become an ordered recipe.
- **B4. Gap finding:** the recipe gets its open questions, each tied to one recipe line.
- **B5. Packaging:** everything becomes one checked recipe file.

### Rules of the boundary

- The intelligent side has one contract: audio in, recipe file out.
- Transcription happens inside B. The clerical side never handles a transcript.
- A4 is the only clerical branch that talks to B.
- B runs once per recording. Nothing in B runs when the user answers a question.

### Who asks the follow-up questions

- B4 writes the questions while building the recipe, one per gap.
- The questions travel inside the recipe file.
- A5 stores them and serves them to the frontend.
- The frontend's Questions panel shows them to the user.
- The user answers, usually after asking the cook.
- There is no chat with the recipe. The app asks the user; the user does not ask the app.

### Frontend elements mapped to branches

| Frontend element | Branches used |
|---|---|
| Login, sign-out | A1 |
| My recipes, Other recipes | A1, A2 |
| Upload | A2, A3, then A4 starts B |
| Status on a card | A4 |
| Recipe page with audio | A1, A2, A3 |
| Questions panel | A5 |
| Recipe actions | A1, A2, A3 |
