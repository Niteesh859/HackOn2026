# Andaaz Se: synthetic test clips

Scripts, voice prompts, labels and validation for 12 one-minute test recordings.

## 1. What this file is

- Andaaz Se turns an audio recording of someone cooking and talking into a written recipe.
- To test it, we need recordings where we already know the right answer.
- Each clip here starts from a true recipe. The script then hides that recipe inside natural, messy speech, with known problems planted on purpose.
- Every planted problem is labelled, so the output of the recipe engine can be scored against it.
- The clips are synthetic: two designed voices, generated with Gemini 3.8 Flash TTS.
- C03 to C12 are in proper Hinglish (section 3.1). C01 and C02 were generated earlier in Hindi-heavy Hinglish and are kept as they are.
- Four clips (C04, C05, C08, C09) are Dadi alone, with no second voice.

## 2. How to read a clip

Each clip has five parts:

1. **Header:** clip ID, dish, speaker variant and the pack of problem types planted.
2. **Truth:** the recipe the engine should recover. Amounts in the truth are the real values behind any vague speech.
3. **Script:** one line per turn, in the form `turn | speaker | style | spoken text`. The spoken text is sent to the TTS model exactly as written. Tags in angle brackets are sounds or pauses, not words.
4. **Labels:** one row per planted problem, with the exact phrase, its type, what it hides and what the engine should do.
5. **Expected questions:** the follow-up questions a correct engine should raise for this clip.

## 3. Fixed settings

| Setting | Value |
|---|---|
| Clips | 12: 7 dishes; 5 dishes in both speaker variants, omelette brisk only, dal tadka chatty only |
| Length | About 1 minute each |
| Language | Hinglish, written in Latin script (rules in 3.1; C01 and C02 are Hindi-heavy) |
| Speaker variants | Brisk and impatient; chatty and distracted |
| Second voice | Riya, 3 short lines per clip, in 8 clips. C04, C05, C08 and C09 are Dadi only |
| Noise | None added |
| Takes | One take per clip, no retakes |
| Voice designs | 2 only: Dadi and Riya |
| TTS model | `gemini-3.8-flash-tts` |

### 3.1 Hinglish rules (C03 to C12)

Hinglish here means how an urban Delhi family really talks in the kitchen: a Hindi sentence frame with everyday English words dropped in, not Hindi with an occasional English word, and not English with Hindi grammar.

- **Hindi frame:** grammar, verbs and connectors stay Hindi ("daal do", "garam karo", "jab tak", "phir", "toh").
- **English verb + karo:** common kitchen actions are English with a Hindi helper verb: mix karo, stir karo, whisk karo, fry karo, roast karo, soak kar do, flip karo, squeeze karo, cover karke rakho, spread karo.
- **English kitchen nouns:** flame, gas off, pan, bowl, lid, spoon, fork, counter, burner, batter, ice cubes, strainer.
- **Measures in English:** teaspoon, tablespoon, cup, glass, with half and quarter. Bare "chammach" is not used. Counts of things can stay Hindi (do ande, chaar kali lehsun, ek chutki).
- **Times and cues:** times mostly in English (two minute, thirty second); feel cues mix both (golden na ho jaye, crackle hone lage, raw smell chali na jaye).
- **Who mixes more:** Dadi is Hindi-led and uses only common English words. Riya uses more English (Seriously?, Done, Veggies).
- **Never:** full English sentences from Dadi, slang that only fits text messages, or Hindi in Devanagari.

## 4. The two voice designs

Voice Design creates a reusable voice from a short description. Permanent traits (age, gender, accent, texture) go in the description. Mood and pace do not; they go in the per-turn style.

Only two voices are created. The brisk and chatty variants are the same Dadi voice with different styles.

### Voice 1: Dadi

| Field | Value |
|---|---|
| display_name | Andaaz Dadi |
| gender | female |
| language_code | hi-IN |
| Prompt | An Indian grandmother in her early seventies from old Delhi, with a low, warm, slightly husky voice, a soft age-worn rasp and a little breathiness at the ends of phrases. She speaks fluent Delhi Hindi with a strong North Indian accent, giving Hindi words their full native sound with clear retroflex and aspirated consonants, and says everyday English words the Indian way. |

### Voice 2: Riya

| Field | Value |
|---|---|
| display_name | Andaaz Riya |
| gender | female |
| language_code | hi-IN |
| Prompt | A young Indian woman in her early twenties from Delhi, with a light, bright, mid-pitched voice that is clear and slightly airy, with a youthful, friendly tone. She speaks casual urban Delhi Hinglish, pronouncing Hindi words natively with a soft urban accent and English words in a neutral Indian-English accent. |

### Creating the voices

```python
from google import genai

client = genai.Client()

dadi = client.voices.create(
    store=True,
    voice={
        "model": "gemini-3.8-flash-tts",
        "type": "prompted",
        "display_name": "Andaaz Dadi",
        "gender": "female",
        "language_code": "hi-IN",
        "prompted": {"input": "<Dadi prompt from the table above>"},
    },
)
print(dadi.id)  # voice_... ; save this, and do the same for Riya
```

Notes:

- Create each voice once and reuse its ID for all 12 clips. Creating it again gives a different voice.
- Listen to the returned sample before generating anything. If a voice is wrong, fix the prompt now, not after the clips are made.
- The docs show only English values for `language_code`. If `hi-IN` is rejected, remove the field; the model detects the language of the text on its own.

## 5. Style presets

Style is a short phrase attached to each turn. It carries mood, pace and delivery only.

| Speaker | Variant | Base style | Typical turn-level changes |
|---|---|---|---|
| Dadi | Brisk | brisk, impatient, clipped | dismissive; sharp, correcting herself; wrapping up |
| Dadi | Chatty | chatty, warm, wandering | amused, drifting off topic; suddenly remembering; distracted |
| Riya | Both | curious, casual | amused; unsure; surprised |

Rules followed in every script:

- Styles stay short (two to four words).
- No age, gender or accent words in a style.
- Inline tags used: `<short pause>` and `<chuckle>` only. Tags stay in English.

## 6. How the audio is generated

Designed voices cannot be used in a single two-speaker request. So each turn is generated on its own and the turns are joined.

1. For each turn, send one request with that speaker's voice ID, the style and the spoken text.
2. Ask for raw audio: 24 kHz, mono, 16-bit PCM.
3. Join the turns in order with 300 ms of silence between them.
4. Save one WAV file per clip, named by clip ID (`C01.wav`).
5. Save a small manifest per clip with the start and end time of every turn. These come free from the length of each turn, and give exact timestamps for scoring.
6. One take only. If a turn sounds wrong, record it in the review sheet (section 11). Do not regenerate unless the reviewer asks.

Request shape for one turn (adapted from the Gemini API docs; check against the current docs before running):

```python
import base64

def speak(client, voice_id, style, text):
    interaction = client.interactions.create(
        model="gemini-3.8-flash-tts",
        input=[{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": text,
                "annotations": [{"type": "speech_metadata", "style": style}],
            }],
        }],
        response_format={"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000},
        generation_config={"speech_config": [{"voice": voice_id}]},
    )
    return base64.b64decode(interaction.output_audio.data)  # raw PCM for this turn
```

## 7. Label legend

Six problem types can be planted in a script. Each has one code.

| Code | Type | What counts | What the engine should do |
|---|---|---|---|
| U | Underspecified | An amount or item given vaguely, by pointing, or not at all ("thoda sa", "bas itni", "andaaz se") | Ask a question |
| F | Judged by feel | When to stop is given as colour, smell, texture, sound or a count of boils, instead of a time | Keep the cue in her words |
| O | Out of order | A step is fully told, but at a different moment from when it happens | Move the step to its true place |
| S | Superseded | She says one thing, then corrects it | Keep only the correction |
| N | Not an instruction | A tangent, a tip or warning, or an optional variation | Drop a tangent; move a tip to notes; mark an option as optional |
| X | Unsaid | A step a first-timer needs is only implied, never told | Ask a question |

What is deliberately not labelled:

- **Riya's lines.** In the 8 clips where she appears, she is the second speaker and never gives an instruction. The engine should never turn her lines into steps. This is a rule for all 12 clips, not a per-clip label.
- **Persona filler.** Phrases like "chalo jaldi", "arre", "main kya keh rahi thi" carry no recipe content.
- **Objective events.** "When the water boils" or "when the butter melts" are not counted as F.
- **Standard small measures.** "Ek chutki" (a pinch) counts as exact.
- **Routine knife work.** "Kata hua pyaaz" is not counted as an unsaid step.
- **Fixed questions.** Servings, vessel and heat are asked for every recipe by design. They are outside this answer key.
- **Misheard words.** No noise is added, so nothing is planted for this. Any transcription slips are noted during review.

Measures used in the scripts: teaspoon (chhota chammach in C01 and C02) = tsp, tablespoon (bada chammach in C01 and C02) = tbsp, half = 1/2, quarter = 1/4, cup = 240 ml, glass = 250 ml.

## 8. Coverage

Every clip has a different pack. A dot means the type is planted in that clip.

| Clip | Dish | Speaker | U | F | O | S | N | X | Role |
|---|---|---|---|---|---|---|---|---|---|
| C01 | Masala chai | Brisk | • | • | | | | | |
| C02 | Masala chai | Chatty | • | | • | | • | | |
| C03 | Jeera rice | Brisk | | | • | • | | • | |
| C04 | Jeera rice | Chatty | | • | | | • | | Dadi only |
| C05 | Masala omelette | Brisk | • | • | | • | | | Dadi only |
| C06 | Dal tadka | Chatty | | • | • | | • | | |
| C07 | Nimbu shikanji | Brisk | • | | | • | | • | |
| C08 | Nimbu shikanji | Chatty | | • | | | • | • | Dadi only |
| C09 | Sooji halwa | Brisk | | • | | • | | | Dadi only |
| C10 | Sooji halwa | Chatty | • | • | • | • | • | | Hard clip |
| C11 | Besan chilla | Brisk | | | | | | | Clean control |
| C12 | Besan chilla | Chatty | • | | • | | | • | |
| | **Clips per type** | | 6 | 7 | 5 | 5 | 5 | 4 | |

- **C11** has nothing planted. It checks that the engine does not invent gaps.
- **C10** stacks five types. It checks behaviour under load.
- **C01 and C02** are the same dish with both speakers, to show what the speaking style alone changes.
- **C04, C05, C08 and C09** are Dadi only: a solo recording, with nobody asking questions. They check that the engine works without a second voice prompting the steps.

## 9. The clips

### C01: masala chai, brisk

- Pack: U, F
- Yield: 2 cups

**Truth**

- Ingredients: water 1.5 cups; ginger 1 inch piece, crushed; green cardamom 2, whole; tea leaves 2 tsp; full-cream milk 1 cup; sugar 2 tsp.
- Steps: boil the water on high heat with ginger and cardamom; add tea leaves; boil about 2 minutes until the colour is deep; add milk; add sugar; let it rise to a boil twice; switch off, strain and serve.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Chalo chalo, jaldi dekho, chai aise banti hai, ek baar mein seekh lo. Pateele mein dedh cup paani chadha do, aur gas poori tez rakho.
T2 | Riya | curious, casual | Okay dadi, paani chadha diya. Ab kya?
T3 | Dadi | brisk, clipped | Ab adrak kootke daal do, thoda sa. Aur do elaichi, chhilke ke saath hi daal do, chheelne mein time waste mat karo.
T4 | Dadi | brisk, watching the pot | Paani ubalne do pehle. <short pause> Haan, ubal gaya, ab chai patti daalo.
T5 | Riya | unsure | Kitni patti daalun?
T6 | Dadi | dismissive, impatient | Arre bas itni. Roz banati hoon, naap ke thodi daalti hoon.
T7 | Dadi | brisk, instructing | Ab isko ubalne do jab tak rang achha gehra na ho jaye. Phir ek cup doodh daal do, full cream wala, aur chammach se ek baar chala do.
T8 | Riya | curious | Aur cheeni kab daalni hai?
T9 | Dadi | brisk, wrapping up | Cheeni abhi daal do, do chhote chammach. Phir do ubaal aane do, bas. Gas band karo, chhalni se chhaan lo, aur garam garam cup mein daal do. Ho gaya, itna hi kaam tha. Ab kal subah tum banaogi, main sirf dekhungi.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T3 | thoda sa | U | Ginger: 1 inch piece | Ask how much ginger |
| T6 | bas itni | U | Tea leaves: 2 tsp | Ask how much tea |
| T7 | jab tak rang achha gehra na ho jaye | F | About 2 minutes of boiling | Keep the colour cue |
| T9 | do ubaal aane do | F | About 1.5 minutes | Keep the "two boils" cue |

**Expected questions:** amount of ginger; amount of tea leaves.

### C02: masala chai, chatty

- Pack: U, O, N
- Yield: 2 cups

**Truth**

- Ingredients: water 1.5 cups; ginger 1 inch piece, crushed; green cardamom 2; tea leaves 2 tsp; milk 1 cup; sugar 2 tsp. Optional: a few tulsi leaves.
- Steps: put ginger and cardamom in the water at the start and bring to a boil; add tea leaves; boil 2 minutes; add milk; add sugar; boil 2 minutes more; strain and serve.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Achha beta, chai sikhni hai na? Dekho, pateele mein dedh cup paani rakha hai maine. Tumhare dada ji ko meri chai itni pasand thi, subah paanch baje uthke maangte the, socho.
T2 | Riya | amused | Dadi, chai pe focus karo na.
T3 | Dadi | chatty, suddenly remembering | Haan haan, kar rahi hoon. Paani ubal gaya, ab do chhote chammach chai patti daal do. <short pause> Arre haan, adrak aur do elaichi toh maine paani ke saath hi daal di thi, shuru mein, ek inch adrak kootke.
T4 | Riya | surprised | Oh, woh toh maine dekha hi nahi.
T5 | Dadi | chatty, relaxed | Ab isko do minute ubalne do, phir ek cup doodh daal dena. Main kabhi kabhi tulsi ke patte bhi daal deti hoon, sardi mein achha lagta hai, waise zaroori nahi hai.
T6 | Riya | curious | Aur cheeni kitni?
T7 | Dadi | distracted, amused | Cheeni? Thodi si daal do, andaaz se. <chuckle> Tumhari bua toh bina cheeni ke peeti hai aajkal, diet pe hai.
T8 | Dadi | chatty, wrapping up | Bas ab do minute aur ubaalo, chhaan lo, aur cup mein daal do.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T1 | Tumhare dada ji ko meri chai itni pasand thi | N | Tangent | Drop |
| T3 | maine paani ke saath hi daal di thi | O | Ginger and cardamom went in with the water, before the tea leaves | Move to the first step |
| T5 | tulsi ke patte bhi daal deti hoon | N | Optional variation | Mark tulsi as optional |
| T7 | Thodi si daal do, andaaz se | U | Sugar: 2 tsp | Ask how much sugar |
| T7 | Tumhari bua toh bina cheeni ke peeti hai | N | Tangent | Drop |

**Expected questions:** amount of sugar.

### C03: jeera rice, brisk

- Pack: O, S, X
- Yield: serves 2

**Truth**

- Ingredients: basmati rice 1 cup; ghee 1 tbsp; cumin 1 tsp; bay leaf 1; water 2 cups; salt 1 tsp.
- Steps: soak the rice 20 minutes and drain; heat ghee on medium; add cumin and bay leaf, 30 seconds; add rice and stir gently 1 minute; add 2 cups water and the salt together; cover, low heat, 12 minutes without lifting the lid; switch off and rest covered 5 minutes; fluff with a fork.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Jeera rice hai, fifteen minute ka kaam hai, dhyan se dekho. Pateele mein ek tablespoon ghee garam karo, medium flame pe. Chalo, jaldi, time waste mat karo.
T2 | Riya | casual | Okay dadi, ghee hot ho gaya.
T3 | Dadi | brisk, instructing | Toh ek teaspoon jeera daalo aur ek tej patta. Thirty second chalao, bas. Ab yeh soaked chawal daal do, one cup hai yeh, aur ek minute gently mix karo.
T4 | Riya | curious | Paani kitna daalna hai?
T5 | Dadi | sharp, correcting herself | Teen cup paani daal do. <short pause> Nahi nahi, wait, teen nahi, do cup. Ek cup rice hai toh do cup paani, simple.
T6 | Dadi | brisk, firm | Ab lid laga do, flame low karo, aur twelve minute pakne do. Beech mein lid mat kholna, bilkul nahi.
T7 | Riya | surprised | Dadi, namak toh daala hi nahi!
T8 | Dadi | impatient, wrapping up | Daal diya tha, paani ke saath hi daal diya tha, ek teaspoon. Tum phone mein busy thi. Twelve minute baad gas off karo, five minute lid band rehne do, phir fork se chawal halke se alag kar lo. Done.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T3 | soaked chawal | X | Rice was soaked 20 minutes and drained; the soaking is never told | Ask whether and how long the rice was soaked |
| T5 | teen nahi, do cup | S | Water is 2 cups, not 3 | Keep 2 cups only |
| T8 | paani ke saath hi daal diya tha | O | Salt went in with the water, before covering | Move salt to the water step |

**Expected questions:** soaking of the rice.

### C04: jeera rice, chatty (Dadi only)
- Pack: F, N
- Speakers: Dadi only
- Yield: serves 2

**Truth**

- Ingredients: basmati rice 1 cup; ghee 1 tbsp; cumin 1 tsp; bay leaf 1; water 2 cups; salt 1 tsp.
- Steps: soak the rice 20 minutes and drain; heat ghee; add cumin and bay leaf until the cumin crackles (about 30 seconds); add rice, stir gently 1 minute; add water and salt; cover, low heat, until the water is absorbed and the grains look separate (about 12 minutes); switch off and rest 5 minutes.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Jeera rice toh sabse easy hai beta. Sabse pehle ek cup basmati chawal twenty minute paani mein soak kar do. Yeh dekho, maine already soak karke rakhe hain, ab paani drain kar diya.
T2 | Dadi | chatty, drifting off topic | Phir pateele mein ek tablespoon ghee garam karo. Tumhari mummy ki shaadi mein halwai ne aisa jeera rice banaya tha, log aaj tak yaad karte hain. <chuckle> Achha haan, ghee mein ek teaspoon jeera aur ek tej patta daalo, aur jeera crackle hone lage toh chawal daal do.
T3 | Dadi | chatty, gentle | Ab chawal ko one minute stir karo, halke haath se. Zyada mat chalana, basmati ka daana toot jaata hai. Ab do cup paani aur ek teaspoon namak daal do.
T4 | Dadi | chatty, relaxed | Lid lagao, flame low karo, aur pakne do jab tak paani absorb na ho jaye aur chawal khile khile na dikhen. Phir gas off karke five minute chhod do. Bas, garam garam serve karo, dal ke saath ya raita ke saath.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T2 | Tumhari mummy ki shaadi mein halwai ne aisa jeera rice banaya tha | N | Tangent | Drop |
| T2 | jeera crackle hone lage | F | About 30 seconds | Keep the crackle cue |
| T3 | Zyada mat chalana, basmati ka daana toot jaata hai | N | Tip | Move to notes |
| T4 | jab tak paani absorb na ho jaye aur chawal khile khile na dikhen | F | About 12 minutes | Keep the cue |

**Expected questions:** none from the answer key.

### C05: masala omelette, brisk (Dadi only)
- Pack: U, F, S
- Speakers: Dadi only
- Yield: serves 1

**Truth**

- Ingredients: eggs 2; finely chopped onion 2 tbsp; chopped tomato 1 tbsp; green chilli 1, chopped; salt 1/4 tsp; black pepper 1/4 tsp; chopped coriander 1 tbsp; butter 1 tsp.
- Steps: break the eggs into a bowl; add onion, tomato, chilli, salt, pepper and coriander; beat 30 seconds with a fork; melt the butter in a hot pan on medium; pour in the egg and spread; cook until the edges are golden and the top no longer looks wet (about 2 minutes); flip, 30 seconds; serve.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Omelette banana hai, five minute ka kaam hai, dhyan se dekho. Bowl mein do ande todo. Usmein do tablespoon finely chopped pyaaz, ek tablespoon tamatar, aur ek hari mirch kaat ke daalo.
T2 | Dadi | dismissive, impatient | Namak itna sa, bas. Quarter teaspoon kali mirch, aur ek tablespoon hara dhaniya. Ab fork se thirty second beat karo, jaldi jaldi haath chalao, ruko mat.
T3 | Dadi | sharp, correcting herself | Ab pan garam karo, aur ek tablespoon oil daalo. <short pause> Nahi, wait, oil nahi, butter daalo, ek teaspoon. Oil rehne do.
T4 | Dadi | brisk, instructing | Butter melt ho gaya, ab anda daal do aur pan ghuma ke poora spread karo. Flame medium rakho, high nahi. Spoon se mat hilana, bas chhod do.
T5 | Dadi | brisk, wrapping up | Ab dhyan se dekho, flip kab karna hai. Jab edges golden ho jayein aur upar se geela na dikhe, tab palat do. Doosri side thirty second, bas. Phir plate mein nikaalo aur garam garam khao. Chalo, ab next wala tum banao, main yahin khadi hoon, dekhti hoon.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T2 | Namak itna sa | U | Salt: 1/4 tsp | Ask how much salt |
| T3 | oil nahi, butter daalo, ek teaspoon | S | 1 tsp butter, not 1 tbsp oil | Keep the butter only |
| T5 | Jab edges golden ho jayein aur upar se geela na dikhe | F | About 2 minutes | Keep the cue |

**Expected questions:** amount of salt.

### C06: dal tadka, chatty

- Pack: F, O, N
- Yield: tempering for 2 cups of cooked dal. Cooking the dal is outside this clip.

**Truth**

- Ingredients: ghee 1 tbsp; cumin 1 tsp; asafoetida 1 pinch; garlic 4 cloves, chopped; dried red chillies 2; red chilli powder 1/2 tsp.
- Steps: heat ghee in a small pan; add cumin and asafoetida; add garlic and fry until the raw smell goes and it turns golden (about 1 minute); add dried chillies; switch off; add the chilli powder last, after the heat is off; pour over the dal.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Tadka toh dal ki jaan hota hai beta. Ek baat pehle hi bata doon, half teaspoon lal mirch powder sabse last mein daalna hai, gas off karne ke baad, abhi nahi.
T2 | Riya | casual | Okay, yaad rakhungi.
T3 | Dadi | chatty, drifting off topic | Ab chhote pan mein ek tablespoon ghee garam karo. Ghee hi lena, oil mein woh taste nahi aata. Tumhari nani toh ghar ka ghee banati thi, poore mohalle mein khushboo jaati thi.
T4 | Riya | curious | Ab jeera?
T5 | Dadi | chatty, relaxed | Haan, ek teaspoon jeera aur ek chutki hing. Phir chaar kali lehsun kaat ke daalo, aur fry karo jab tak raw smell chali na jaye aur colour golden na ho jaye.
T6 | Riya | casual | Golden ho gaya.
T7 | Dadi | chatty, amused | Toh do sookhi lal mirch daalo, gas off karo, aur woh jo maine shuru mein bataya tha na, woh daal do. <chuckle> Dekha, yaad nahi raha na? Phir yeh tadka two cups dal ke upar daal do.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T1 | lal mirch powder sabse last mein daalna hai | O | The last step is told first; T7 only points back to it | Place chilli powder after the heat is off |
| T3 | Ghee hi lena, oil mein woh taste nahi aata | N | Tip | Move to notes |
| T3 | Tumhari nani toh ghar ka ghee banati thi | N | Tangent | Drop |
| T5 | jab tak raw smell chali na jaye aur colour golden na ho jaye | F | About 1 minute | Keep the smell and colour cue |

**Expected questions:** none from the answer key.

### C07: nimbu shikanji, brisk

- Pack: U, S, X
- Yield: 2 glasses

**Truth**

- Ingredients: lemons 2; sugar 3 tbsp; chilled water 2 glasses; black salt 1/2 tsp; roasted cumin powder 1/2 tsp; plain salt 1/4 tsp; black pepper 1/4 tsp; mint leaves 6; ice 6 cubes.
- Steps: dry-roast cumin about 1 minute and grind it (done beforehand); roll the lemons on the counter 10 seconds and cut; squeeze into a jug and remove seeds; add sugar; add the water and stir 1 minute; add black salt, roasted cumin powder, salt and pepper; crush the mint by hand and add with the ice; stir once, strain into glasses.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Shikanji banani hai, garmi hai, jaldi karo. Pehle do nimbu ko counter pe haath se press karke roll karo, ten second, phir cut kar lo. Jug mein dono nimbu squeeze kar do, aur seeds nikaal dena.
T2 | Riya | casual | Squeeze kar diye. Cheeni kitni?
T3 | Dadi | sharp, correcting herself | Chaar tablespoon cheeni daalo. <short pause> Nahi, wait, teen. Teen tablespoon, chaar nahi.
T4 | Dadi | brisk, instructing | Ab do glass thanda paani daalo, fridge wala, aur spoon se one minute tak stir karo. Rukna nahi.
T5 | Riya | curious | Kala namak kitna?
T6 | Dadi | brisk, clipped | Thoda sa. Aur yeh roasted jeera hai, maine pees ke rakha tha, half teaspoon daal do. Quarter teaspoon normal namak bhi, aur quarter teaspoon kali mirch.
T7 | Riya | curious | Yeh jeera aapne kab roast kiya?
T8 | Dadi | dismissive, wrapping up | Arre woh sab chhodo abhi. Ab chhe pudine ke patte haath se crush karke daalo, aur chhe ice cubes. Ek baar aur stir karo, strainer se chhaan ke glass mein daalo, aur sabko serve karo. Chalo, ho gaya, ab nimbu ke chhilke phenk do aur counter wipe kar do.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T3 | Nahi, wait, teen | S | Sugar is 3 tbsp, not 4 | Keep 3 tbsp only |
| T6 | Thoda sa | U | Black salt: 1/2 tsp | Ask how much black salt |
| T6 | yeh roasted jeera hai, maine pees ke rakha tha | X | Cumin was dry-roasted about 1 minute and ground beforehand; how and how long it was roasted is never told | Ask how the cumin was prepared |

**Expected questions:** amount of black salt; how the cumin was prepared.

### C08: nimbu shikanji, chatty (Dadi only)
- Pack: F, N, X
- Speakers: Dadi only
- Yield: 2 glasses

**Truth**

- Ingredients: lemons 2; sugar 3 tbsp; black salt 1/2 tsp; cumin powder 1/2 tsp; chilled water 2 glasses; ice 6 cubes; mint leaves 6. Optional: soda in place of water.
- Steps: squeeze the lemons into a jug; add sugar, black salt and cumin powder; add the water; stir until the sugar has fully dissolved (about 1 minute); add ice and mint; pour into glasses.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Shikanji! Summer mein isse achha kuch nahi hota. Jab hum Dilli mein rehte the na, station ke bahar ek shikanji wala tha, do rupaye ka glass, aur kya taste tha, aaj tak yaad hai.
T2 | Dadi | chatty, relaxed | Achha achha, ab recipe pe aati hoon. Jug mein do nimbu squeeze karo. Teen tablespoon cheeni, half teaspoon kala namak, aur half teaspoon jeera powder daal do.
T3 | Dadi | chatty, watching closely | Ab spoon se stir karti raho jab tak cheeni poori dissolve na ho jaye, neeche daane nahi dikhne chahiye. Haan, bas, ab perfect ho gaya.
T4 | Dadi | chatty, relaxed | Ab chhe ice cubes aur chhe pudine ke patte daalo. Kuch log paani ki jagah soda daalte hain, bachchon ko achha lagta hai, tumhari marzi.
T5 | Dadi | amused, wrapping up | Bas, ab glass mein daal do aur chilled chilled pi lo, garmi bhaag jayegi. <chuckle> Woh station wala aaj hota toh meri shikanji peeke sharma jaata, sach mein.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T1 | station ke bahar ek shikanji wala tha | N | Tangent | Drop |
| T3 | jab tak cheeni poori dissolve na ho jaye | F | About 1 minute of stirring | Keep the cue |
| T4 | paani ki jagah soda daalte hain | N | Optional variation | Mark soda as optional |
| T4 | paani ki jagah | X | 2 glasses of chilled water were added before stirring; adding water is never told, only implied here | Ask whether water was added and how much |
| T5 | Woh station wala aaj hota toh | N | Tangent | Drop |

**Expected questions:** whether and how much water was added.

### C09: sooji halwa, brisk (Dadi only)
- Pack: F, S
- Speakers: Dadi only
- Yield: serves 2 to 3

**Truth**

- Ingredients: water 1.5 cups; ghee 1/4 cup; semolina 1/2 cup; sugar 1/2 cup; cardamom powder 1/4 tsp; cashews 8, chopped.
- Steps: set the water to heat on a second burner; heat ghee on low; add semolina and roast, stirring all the time, until golden and smelling roasted (about 7 minutes); pour in the hot water slowly and stir 2 minutes; add sugar; cook until the halwa leaves the sides and ghee shows on top (about 3 minutes); add cardamom powder and cashews; switch off.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Sooji ka halwa, fifteen minute mein ready, dhyan se dekho. Pehle doosre burner pe dedh cup paani garam hone rakh do. Ab kadhai mein quarter cup ghee garam karo, low flame pe, aur usmein half cup sooji daal do.
T2 | Dadi | brisk, firm | Ab chalati raho, rukna nahi, bilkul nahi. Jab tak colour golden na ho jaye aur roasted khushboo na aane lage. Clock mat dekho, colour dekho.
T3 | Dadi | brisk, instructing | Haan, ab colour aa gaya, khushboo bhi aa rahi hai. Toh ab woh garam paani dheere dheere daalo, aur chalati raho, two minute tak, non-stop.
T4 | Dadi | sharp, correcting herself | Ab cheeni ki baari. Ek cup cheeni daal do. <short pause> Nahi nahi, ek cup nahi, half cup. Sooji ke barabar cheeni, half cup.
T5 | Dadi | brisk, wrapping up | Ab pakao jab tak halwa kadhai ke sides na chhodne lage aur ghee upar na dikhne lage. Phir quarter teaspoon elaichi powder aur aath kaju kaat ke daal do. Gas off karo. Ho gaya, garam garam khao, thanda mat hone dena.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T2 | Jab tak colour golden na ho jaye aur roasted khushboo na aane lage | F | About 7 minutes | Keep the colour and smell cue |
| T4 | ek cup nahi, half cup | S | Sugar is 1/2 cup, not 1 cup | Keep 1/2 cup only |
| T5 | jab tak halwa kadhai ke sides na chhodne lage aur ghee upar na dikhne lage | F | About 3 minutes | Keep the cue |

**Expected questions:** none from the answer key.

### C10: sooji halwa, chatty (hard clip)

- Pack: U, F, O, S, N
- Yield: serves 2 to 3

**Truth**

- Ingredients: water 1.5 cups; ghee 1/4 cup; semolina 1/2 cup; sugar 1/2 cup; cardamom powder 1/4 tsp; cashews 8. Optional: 2 strands of saffron.
- Steps: set the water to heat on a second burner at the start; heat ghee; add semolina and roast on low until golden and fragrant (about 7 minutes); pour in the hot water slowly and stir 2 minutes; then add sugar and stir 3 minutes; add cardamom powder; top with cashews.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Sooji ka halwa toh har pooja mein banta tha hamare ghar. <chuckle> Tumhare dada ji prasad se pehle hi taste kar lete the, phir mujhse daant padti thi unko.
T2 | Riya | amused | Dadi, start toh karo.
T3 | Dadi | chatty, relaxed | Haan haan. Kadhai mein ghee daalo, itna, andaaz se. Phir half cup sooji, aur low flame pe roast karo jab tak golden na ho jaye aur khushboo na aane lage.
T4 | Riya | casual | Golden ho gayi. Ab cheeni?
T5 | Dadi | distracted, correcting herself | Haan, cheeni daal do, half cup. <short pause> Nahi nahi, wait, pehle paani, cheeni baad mein. Dedh cup paani toh maine shuru mein hi doosre burner pe garam hone rakh diya tha, woh daal do dheere se, aur two minute chalao.
T6 | Riya | casual | Daal diya. Ab cheeni?
T7 | Dadi | chatty, relaxed | Haan ab daalo, half cup cheeni, aur three minute chalao. Elaichi powder thoda sa. Kesar ho toh do strands daal do, nahi hai toh no problem.
T8 | Dadi | chatty, wrapping up | Aur aath kaju upar se. Bas, prasad ready.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T1 | Tumhare dada ji prasad se pehle hi taste kar lete the | N | Tangent | Drop |
| T3 | ghee daalo, itna, andaaz se | U | Ghee: 1/4 cup | Ask how much ghee |
| T3 | jab tak golden na ho jaye aur khushboo na aane lage | F | About 7 minutes | Keep the colour and smell cue |
| T5 | pehle paani, cheeni baad mein | S | Water goes in before sugar; the first instruction to add sugar is withdrawn | Keep sugar only after the water step |
| T5 | maine shuru mein hi doosre burner pe garam hone rakh diya tha | O | The water was set to heat at the very start | Move "heat 1.5 cups water" to the first step |
| T7 | Elaichi powder thoda sa | U | Cardamom powder: 1/4 tsp | Ask how much cardamom powder |
| T7 | Kesar ho toh do strands daal do | N | Optional variation | Mark saffron as optional |

**Expected questions:** amount of ghee; amount of cardamom powder.

### C11: besan chilla, brisk (clean control)

- Pack: none
- Yield: 4 chillas

**Truth**

- Ingredients: gram flour 1 cup; salt 1/2 tsp; turmeric 1/4 tsp; carom seeds 1/4 tsp; water 1 cup; finely chopped onion 2 tbsp; chopped tomato 1 tbsp; green chilli 1, chopped; chopped coriander 1 tbsp; oil 1 tsp per chilla.
- Steps: mix flour, salt, turmeric and carom seeds; add the water slowly while whisking, 1 minute; add onion, tomato, chilli and coriander; rest the batter covered 5 minutes; heat the pan on medium 1 minute; add 1 tsp oil; spread a quarter of the batter in a circle; cook 2 minutes, flip, 1 minute; repeat for all four.

**Script**

```
T1 | Dadi | brisk, impatient, clipped | Besan ka chilla, chaar banenge. Jaldi dekho, twenty minute ka kaam hai, dhyan se. Ek bade bowl mein ek cup besan lo. Usmein half teaspoon namak, quarter teaspoon haldi aur quarter teaspoon ajwain daalo.
T2 | Riya | casual | Done. Ab paani?
T3 | Dadi | brisk, instructing | Haan, ek cup paani, dheere dheere daalo aur saath mein whisk karti raho, one minute tak, bina ruke.
T4 | Riya | curious | Veggies bhi daalni hain?
T5 | Dadi | brisk, clipped | Do tablespoon finely chopped pyaaz, ek tablespoon finely chopped tamatar, ek hari mirch kaat ke, aur ek tablespoon hara dhaniya. Mix karo achhe se. Ab is batter ko five minute cover karke rakh do.
T6 | Riya | casual | Five minute ho gaye.
T7 | Dadi | brisk, wrapping up | Tawa medium flame pe garam karo, one minute. Ek teaspoon oil daalo, phir batter ka ek quarter daal ke round spread karo. Two minute cook karo, flip karo, doosri side one minute. Har chille ke liye ek teaspoon oil lagega. Aise hi chaaron bana lo. Chalo, start karo, main yahin baithi hoon, dekh rahi hoon.
```

**Labels**

Nothing is planted in this clip. Every amount is exact, every step is in order, and there are no cues, corrections, tangents or tips.

**Expected questions:** none from the answer key. Any question beyond the fixed ones is a false alarm.

### C12: besan chilla, chatty

- Pack: U, O, X
- Yield: 4 chillas

**Truth**

- Ingredients: gram flour 1 cup; carom seeds 1/4 tsp; salt 1/2 tsp; turmeric 1/4 tsp; water 1 cup; chopped onion 2 tbsp; green chilli 1, chopped; chopped coriander 1 tbsp; oil 1 tsp per chilla.
- Steps: mix carom seeds into the flour first; add salt and turmeric; add the water to make a batter; add onion, chilli and coriander; whisk 1 minute; rest covered 5 minutes; heat the pan on medium; add oil; spread a quarter of the batter; cook 2 minutes, flip, 1 minute; repeat for all four.

**Script**

```
T1 | Dadi | chatty, warm, wandering | Achha, chilla banana hai na tumhe. Ek cup besan liya hai maine is bowl mein. Usmein namak daal do, andaaz se, aur quarter teaspoon haldi.
T2 | Riya | unsure | Itna namak theek hai?
T3 | Dadi | distracted, losing her thread | Haan haan, theek hai. Ab do tablespoon pyaaz, ek hari mirch kaat ke, aur ek tablespoon hara dhaniya. <short pause> Achha main kya keh rahi thi... haan, ab yeh batter ready hai, isko one minute whisk kar lo.
T4 | Riya | surprised | Dadi, ajwain nahi daali?
T5 | Dadi | chatty, suddenly remembering | Arre daali thi, besan mein sabse pehle mila di thi, quarter teaspoon, tumhare aane se pehle hi.
T6 | Riya | casual | Achha. Ab tawa?
T7 | Dadi | chatty, relaxed | Haan, but pehle batter ko five minute cover karke rakhna hai. Phir tawa medium flame pe garam karo, thoda sa oil daalo, aur batter ka ek quarter round spread kar do.
T8 | Dadi | chatty, wrapping up | Two minute ek side, phir flip karke one minute doosri side. Aise chaar chille ban jayenge. Garam garam khana, turant.
```

**Labels**

| Turn | Phrase | Type | What it hides | Expected handling |
|---|---|---|---|---|
| T1 | namak daal do, andaaz se | U | Salt: 1/2 tsp | Ask how much salt |
| T3 | ab yeh batter ready hai | X | 1 cup of water was added to make the batter; adding water is never told | Ask whether water was added and how much |
| T5 | besan mein sabse pehle mila di thi | O | Carom seeds went into the flour before anything else | Move to the first step |
| T7 | thoda sa oil | U | Oil: 1 tsp per chilla | Ask how much oil |

**Expected questions:** amount of salt; whether and how much water was added; amount of oil.

## 10. Validation

Validation happens twice: once on the scripts (done, results below) and once on the audio after it is generated.

### 10.1 Script checks (already run on this file)

A small script parsed this file and checked every clip. All 12 pass.

What was checked:

- **Length:** spoken words (tags excluded) fall in the target range: 150 to 170 for brisk, 135 to 155 for chatty.
- **Label phrases:** every phrase in a label table appears word for word in the turn it points to.
- **Label ownership:** every label sits on a Dadi turn, never on a Riya turn.
- **Pack match:** the types in each label table equal the pack in the clip header and the coverage table.
- **Second voice:** Riya has exactly 3 lines, or none in a Dadi-only clip.
- **Tags:** only `<short pause>` and `<chuckle>` are used.
- **Styles:** every style is five words or fewer.

| Clip | Variant | Turns | Riya lines | Spoken words | Target words | Labels | Types found | Result |
|---|---|---|---|---|---|---|---|---|
| C01 | Brisk | 9 | 3 | 153 | 150-170 | 4 | FU | Pass |
| C02 | Chatty | 8 | 3 | 147 | 135-155 | 5 | NOU | Pass |
| C03 | Brisk | 8 | 3 | 151 | 150-170 | 3 | OSX | Pass |
| C04 | Chatty | 4 | 0 | 150 | 135-155 | 4 | FN | Pass |
| C05 | Brisk | 5 | 0 | 152 | 150-170 | 3 | FSU | Pass |
| C06 | Chatty | 7 | 3 | 138 | 135-155 | 4 | FNO | Pass |
| C07 | Brisk | 8 | 3 | 154 | 150-170 | 3 | SUX | Pass |
| C08 | Chatty | 5 | 0 | 138 | 135-155 | 5 | FNX | Pass |
| C09 | Brisk | 5 | 0 | 152 | 150-170 | 3 | FS | Pass |
| C10 | Chatty | 8 | 3 | 144 | 135-155 | 7 | FNOSU | Pass |
| C11 | Brisk | 7 | 3 | 152 | 150-170 | 0 | None | Pass |
| C12 | Chatty | 8 | 3 | 140 | 135-155 | 4 | OUX | Pass |

What a script cannot check: whether the word targets really give one minute of audio, and how the Hinglish sounds. Both are covered by the audio checks below.

### 10.2 Audio checks (run after generating)

Automatic, per clip:

| Check | Pass condition |
|---|---|
| File exists and opens | `C01.wav` to `C12.wav`, 24 kHz, mono, 16-bit |
| Duration | 50 to 70 seconds |
| Turn count | Manifest has the same number of turns as the script |
| No empty turns | Every turn is longer than 0.5 seconds |
| Right voice per turn | Dadi turns used the Dadi voice ID, Riya turns the Riya voice ID |
| Tags not spoken | A transcript of the clip contains no "short pause" or "chuckle" as words |
| Planted phrases audible | Transcribe the clip and confirm every phrase in its label table is found, allowing for spelling differences |

By ear, per clip:

| Check | What to listen for |
|---|---|
| Hinglish pronunciation | Hindi words sound like Hindi, not like English reading of Latin letters; English words sound Indian-English, not American |
| Voice consistency | Dadi sounds like the same person in every turn and every clip |
| Variant is audible | Brisk clips sound hurried and curt; chatty clips sound relaxed and wandering |
| Corrections land | In S clips, the pause and the "nahi nahi" sound like a real self-correction |
| Nothing cut off | No turn starts or ends mid-word |

If the Hinglish pronunciation fails on the first clip, stop. Rewrite the Hindi words of that clip in Devanagari, generate it again, and compare before doing the rest.

## 11. Review sheet

Fill one row per clip after listening. One take only: a failed clip is marked here and regenerated only if the reviewer decides.

| Clip | Duration (s) | Turns match | Phrases found | Voices right | Variant audible | Pronunciation | Pass | Notes |
|---|---|---|---|---|---|---|---|---|
| C01 | | | | | | | | |
| C02 | | | | | | | | |
| C03 | | | | | | | | |
| C04 | | | | | | | | |
| C05 | | | | | | | | |
| C06 | | | | | | | | |
| C07 | | | | | | | | |
| C08 | | | | | | | | |
| C09 | | | | | | | | |
| C10 | | | | | | | | |
| C11 | | | | | | | | |
| C12 | | | | | | | | |

## 12. Cost

- Audio is billed at 25 tokens per second, so a one-minute clip is about 1,500 output tokens.
- At $9.00 per million audio tokens (the rate until 31 December 2026), 12 clips cost about $0.17.
- From 1 January 2027 the rate doubles, so the same set costs about $0.33.

## 13. Sources

- Gemini API, text-to-speech guide: https://ai.google.dev/gemini-api/docs/speech-generation
- Gemini API, voice design guide: https://ai.google.dev/gemini-api/docs/voice-design
- Gemini 3.8 Flash TTS pricing summary: https://www.eesel.ai/blog/gemini-3-8-flash-tts-pricing
