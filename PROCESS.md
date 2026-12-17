# Process

How this was built with Claude Code: the session transcripts, seven annotated prompts, and a reflection.

## Transcripts

_TODO (Sophie): add the exported session file(s) and list them here, labeled. The main session used forked subtasks for the mock data, tools and planner, eval harness, README, CLI and eval runs; note whether their transcripts are included._

## Annotated highlights

The prompts below are quoted in full, exactly as sent, typos included. Text I pasted into a prompt from my notes is part of the quote.

### 1. Design prompt

> the goal here is to build a single-turn travel idea agent such that the input will be a user giving a string that could potentially provide the origin, destination, and budget, and also characteristics of the accommodation of the destination that they're looking for. The output must be a structured type, giving destinations, reasoning, rough budget, and the caveats. Since it's a structured type, I think we should be using Pydantic AI. And we should be giving a possible plan. What I specified of destinations, reasoning, etc., is when it's able to return with a plan. And we should also have a type of not being able to return a plan. In this case, it's when we are having to ask questions. This is kind of our graceful handling of when we are missing critical information. We then need to be asking questions, or there is just something critically wrong with the budget or the destination that it's not possible to route that way, or anything like that. And in terms of handling the flag and degrade, what I am thinking is: if they are going over budget, then we can definitely flag it, especially if it's in the request of the input. We degrade when there's something that doesn't necessarily align with the requirement of certain qualities.
>
> For example, if the budget is extremely low and we're going to a really expensive destination, it's just not possible. We can find cheap accommodation, but inside the quality of what the customer describes, they want an expensive and luxurious place, which won't be possible. So that I consider it as a degrade, we can ignore certain qualities to make it fit. We don't necessarily have to flag it.
>
> For tools, I think it's reasonable to have several tools. For the basics, we will have search destinations, search accommodations, and search flights, in which we will be finding the particular flight information, flight ID, and accommodation ID. The reason we're doing ID is because we want to avoid hallucinations if possible, especially when we're passing just regular names that could exist in multiple countries. We want to reduce the confusion.
>
> however, this also brings up the case where, if we aren't provided with a destination or if it has a typo, then we need to be able to have a way of matching it, right?
>
> I think we also need to create a tool which allows the planner agent, I think, to call on a list of all the possible cities based on the requirement. For example, if it's asking for a country in Europe, then we can filter based on continent.
>
> That leads to the data question: we need to have a continent column, and we can specify based on the continent and then narrow down to the city based on the description of what the user needs.
>
> And we must also have a budget tool that we can call on to calculate the budget for, let's say, how many nights in which accommodation. We must also accommodate multiple accommodations and multiple flights. Especially when we are returning the budget, we should also return a breakdown of the total flight cost, the total accommodation cost, and the total cost. And I think, to make the search a little bit easier for when the budget is not necessarily given or a given, the planner can easily filter the search (search flight, search accommodation) by putting a limit price on it.
>
> the data we will need to mock up: we will have to have destinations, flights, and accommodations. For flights specifically, we need to account for search of pairing. If we have an origin and destination, if it's a return flight, it should also be searchable. We're making the assumption that it's going to be the same price for ease of V0. Also, we will be creating a description for each one of the destinations, potential, and accommodations as well (because that is needed to narrow down what the customer's requirements are on the characteristics and qualities of the travel). That also means that we may need to narrow down. For each one of the cities, we need to know also which country it is in and which continents it is in. That's often how people refer to it. It may be even which continents it is in, so that when they say, "Hey, I want to go to Asia, I want to go to Southeast Asia, I want to go to Europe," we can choose from the subset. Each one of the flights and accommodations needs to have a price, and the flight is per run, and the accommodations are per night. This way, when we calculate the budget, it will be the number of days that we stay there and the per-night cost. There is an example of a family of four kids, and I want to make the assumption in this case that if there are more than two people, then a second room is required (such that every room, every booking, only allows for two people). This is a huge assumption, but I'm making it.
>
> For this agent, I think we can simply have a planner agent which is responsible for interpreting what the customer's needs are and finding a fitting origin or destination. Fitting origin means that there are some cases where it refers to a place as the origin and anything that refers to a city or a continent as the destination. It cannot hallucinate, so if an origin is not provided, it cannot add an origin. And it will map it to the right destination. Based on the budget, if given, it will find a flight, and it will find an accommodation. And because we also have the option of not having a plan available, if, for example, we're missing the origin, we're missing a destination, and we're missing a budget, that is something that we cannot work with. We need to propose the default question: "Is there a destination?" or "Where are you going from?" Kind of a default question that we need to ask. That must be coded up such that anything that does cannot fall into a plan. It needs to have this fallback response. Here, I kind of want to give a bit more context on the assumptions and constraints and potential cases that I can foresee from the given examples. First, when we're giving "nothing cheap," that doesn't specify anything: no origin, no destination, no budget. There is technically a budget, but there are no qualitative params ready available, like saying a place, a continent, or anything like that, to help narrow it down. It is just "cheap," so as a product choice, I don't think we should be providing a plan based on this. I'm always making the assumption that the cost is based in US dollars. If a given budget does not really make sense, it will try to accommodate it by losing some of the qualities that the user asks for, but the origin, destination, and budget must be hardcore followed. It can lose on some of the qualities that it asks for, but it cannot lose on the core elements. In the case that no origin is provided, that means we won't be able to provide a flight. That means we should just base our budget on accommodations at the destination. We just ignore flight, so that's kind of how we deal with a missing origin. In most cases, unless nothing is mentioned (like "cheap"), I think we will be able to derive a destination based on qualitative requirements. In the case of no budget, I think it's whatever is closest to the qualitative descriptions. If there are no qualitative descriptions, then we just pick any one of them.
>
> Coming to a few of the failure potentials:
> - The cheap, when it says, "when it has to ask a question."
> - If it's just impossible to route to a destination that's being very, very specified. If it's asking to route to Tokyo and we don't have a flight to Tokyo, then that requires "cannot make a plan."
>
> I do not want to give a plan to another place, so something like this must be rejected with a "cannot plan." It's like when it also has no information, like the cheap. That's a repeat.
>
> Other than that, I think those are all the cases I can think of right now.
>
> I think a Gemini Flash model will work the best, so we will need to implement a Google API key.
>
> Is for the evaluation part. I think you can include the examples listed in the given instructions. Inside the evaluation, we want to have two dimensions:
> 1. Are we able to follow the instructions? We are picking the destinations which satisfy the constraint. We're picking the flights which are actually from the origin to the picked destination. Does the accommodation satisfy the description? Does the destination satisfy some of the requirements that the user has asked? And the second part is: did they do the math correctly? Meaning, is it actually under the budget? Is the calculation actually correct?
>
> In this particular agent project, it's being asked to explicitly keep out a UI, a multi-turn conversation, no accounts, and certainly none of the production concerns. It doesn't have to be perfect, and no data or API, so I'm keeping all of those. And I'm going to keep the planning also kind of simple. In the inputs examples, there is one that has multi-day and a multi-destination, and I think we will keep it just to two. We will make the assumption that all the destinations have direct flights. If it doesn't, we're going to do a "cannot plan" to limit the complications of this.
>
> I like to process by first jotting all of this down into an artifact and breaking the implementation plan into pieces first. Then I will review it bit by bit, and then we can merge them in.
>
> I like to break it into small PRs based on the area that we're working on. For each PR, I'd like them to take on as draft PRs, committed and pushed, and I will merge them. I will ask you to merge them once I have reviewed them.
>
> Normally, I would ask for code review, an audit, and for Codex to go over it again, but I think for the sake of time, I will ignore that part for today.
>
> I want you to go over everything I've said and review it against the instructions I've been given. If you think there are specific things which should be included or excluded, then we need to talk about it over, and you must provide a reason.

- **What I was trying to do:** Put a framework in place that I could work from and iterate on.
- **What the tool gave back:** Suggestions, the places where my design was lacking, and recommendations.
- **What I kept, changed, or threw away, and why:** I kept some and rejected others, either to keep priorities and complexity down or because the model had misread my context.

### 2. Reply to the review

> First, the degrade and flags, I think, should both end in caveats. If there is something to flag as being over budget, we should definitely flag it. And one thing to add: I think the caveats should be a list of strings, maybe.
>
> I would say that the budget must be strictly followed if the user does not indicate that the budget could be flexible. If the budget is said to be flexible or they specifically ask to be flagged, like in the example, then we flag it as a caveat.
>
> Especially for the budgeting and calculations, it should be retrieving from ID, and it should be calculating using code. The AI, the LLM, should not be calculating a sum. The tool call to the budget estimation is where that's really important.
>
> I don't really get the third eval dimension of outcome correctness because, technically, the first one, "Did it follow through with the instructions?" (follow-through), is already checking on the correctness. We also have a check on the budget, so I think there's that. And you're asking. There's one thing that is interesting: the feasibility, which I think should be checked within the budget. Check on the calculations of numbers.
>
> I think the infrastructure failures are a very good raise. In the case that Google API fails, then we need to be able to handle that.
>
> I would be happy to cut the multi-leg trips if the example that I'm interpreting is actually not a two-destination trip, because I thought it is. A separate list cities tool and typo matching. I did mention, when I mentioned tools, that it should be able to call on the same data, but not as a search, but as a list of all the available cities and their descriptions based on a filter for continent or region. So I guess that was somehow missed. And the search: we could do similarities, but I think with the planner available, let's try a version that just goes off of description. If it's not performant enough, I think we might want to consider similarities since that's a faster search.
>
> For the LLM as a judge, I was thinking of it more in the eval section, in the eval, to determine: Is the accommodation actually fitting to the quality described? Is the destination actually desired? Basically, did it follow through with its instructions?
>
> I wasn't typical. I wasn't really trying to have it as an LLM as a judge that's right inside the agent itself. We could potentially add that, but that's too much work for V0.
>
> Good, good suggestion for trip length and travelers. We always just assume that there's only going to be two, and then we have five days. That's good. It gives us a bit of a suggestion, but we must, I think, add in the caveat that we are making assumptions. Everything that we have decided that kind of made assumptions needs to end up in the caveat, I think.
>
> Very good point on the season part. I'm thinking maybe in the destinations, since warm is something that people specifically want, maybe we should do which times each one of the destinations is actually warm in the data part.
> We could do eval cases beyond the seven, but for now, I just want to keep it to the seven.
>
> In terms of the process.md, since I do need to return that, I think we can work on it later.
>
> The interaction with the agent itself should be just like a Python run of a function.  Is there anything else that you need from me? I have the Google API key, and I just need to add it once you start building. Is the artifact updated?

- **What I was trying to do:** Spell out the graceful handling the brief asks for, which my first framework had left vague.
- **What the tool gave back:** A spec with my decisions in it and four open questions.
- **What I kept, changed, or threw away, and why:** Flags and degrades both end in the caveats, so nothing the agent drops is hidden.

### 3. List, not search

First prompt:

> I do want to create a list of accommodations as well, because we want to also search by destination and then see what the list of available accommodations is, and then look at what descriptions there are and what the prices are. Instead of "search accommodations," it is more like "list them out based on certain filters based on the destination ID." Is that how the function works now?

Follow-up, two prompts later:

> In addition, the planner should be able to identify this is the same way everybody else spells Tokyo and make sure that it's not case-sensitive to the search flights search. It can also handle a flight/airport search as well, so that we know where it's coming from and going to. In the case that it's not standard, then maybe try to list the destinations and then try to use LLM fuzzy match (instead of building a separate one) to find which destination it is actually referring to.

- **What I was trying to do:** Confirm the tool lists every stay in a destination for the planner to choose from, since I had forgotten one city has several options with their own descriptions and prices.
- **What the tool gave back:** Confirmation that it already did, and a rename from `search_accommodations` to `list_accommodations`.
- **What I kept, changed, or threw away, and why:** I kept the rename, because the name should say what the tool does.

### 4. Hallucination eval

> I think I want to add one more eval: the detection of hallucinations, because it could be following instructions, but it could be hallucinating. Let's add one more to the eval. Can you update the plan for this? Update the artifact plan for this? And I have a subtask running the eval part. Can you also communicate with that subtask to add the hallucinations detection?

- **What I was trying to do:** Catch what follow-through can't: a plan can follow every instruction and still invent an origin or a traveller count to make itself fit.
- **What the tool gave back:** Four checks on what the model writes itself, two in code and two by LLM judge.
- **What I kept, changed, or threw away, and why:** I kept all four, because they caught the problems that came from assumptions I had made, such as the invented budget and the traveller count.

### 5. Gemini timeout

Question first:

> what is this hang and request time out?

Then, after the cause was confirmed:

> let's do a fix for this kind of gemini timeout at 60s so we don't wait for the 25 min and just get a failure error instead

- **What I was trying to do:** Get a failure instead of an endless wait, after my background eval and my own terminal run both hung far longer than a Flash call should, which is the kind of stall that also happens in production.
- **What the tool gave back:** A 60-second deadline on each model request that returns an error, on top of the retries we already had for rate limits and server errors.
- **What I kept, changed, or threw away, and why:** I kept 60 seconds, because after a successful run on 3.1 Flash-Lite a normal request finishes well inside it.

### 6. Negative budget

> Looking at PR 3, I think we should also add checks on invalid values of budget as well. And most likely, it's due to a typo, so we're going to make the assumption that it's a typo if it's a negative cash amount.

- **What I was trying to do:** Handle a negative budget as a typo instead of an error, which occurred to me while reading a test in the tools PR.
- **What the tool gave back:** Negative price caps in the tools are read as positive, and a negative stated budget is corrected with a caveat.
- **What I kept, changed, or threw away, and why:** I kept it, because a negative amount makes no sense as a budget and is far more likely a slip than something to reject.

### 7. Eval triage, then the hallucinated budget

Three prompts, in order, after the first full eval run passed every check on 1 of 7 cases.

> what are the hallucinations and follow through errors? give me the exact examples and fails

> The first one, family spring break one: is it the handling in planner that's ignoring the possibility of just working on accommodations? I think Santorini, is it being added as an exclude list? Is there an exclude list?
>
> So somehow the judge is hallucinating. We have the temperature tuned to zero for the judge as well. And is the judge not pulling actual data and verifying against it?

> Why is there a hallucinated budget? This makes no sense. Is stated budget kind of a required field? If it is, it needs to be an optional field. This thing: if the reasoning is well rated, that's fine. I don't think that goes against what people are looking for. Okay, maybe we change the default to one traveler by default instead of two. Can we change that? I don't see a problem with the Tokyo one. Can we get the changes moving for now, and then we can talk about the rest of the details?

- **What I was trying to do:** Read at least one full eval run closely, failure by failure, since the delays meant I couldn't get as many runs through as I wanted.
- **What the tool gave back:** Each failure with the request, the agent's own text and the judge's verdict, which showed a field the model was forced to fill, missing model settings, and a judge that was often wrong.
- **What I kept, changed, or threw away, and why:** I kept the fixes for what I spotted, the forced field and the model settings among them, and they worked on the rerun; the judge still needs work I didn't have time for.

## Reflection

### Overall approach

I planned first. I read the brief and wrote down a rough framework covering as many of the usual decisions as I could think of, then asked Claude to push back on it and add to it.

Normally I would start by researching the existing code, infrastructure and process. This project starts from scratch, and it is a basic MVP, so I did no research on the codebase or on the model.

I stayed in tight control of the requirements and let the agent drive how each part was built. It is good at error cases and tests, and reading the tests it wrote often made me think of more cases to handle.

### What I reviewed by hand vs. trusted

I review a lot by hand, but not every line. I skim for the things everything else depends on.

- **Read closely:** the data models, since everything is built on them; the mock data, to check it covers the brief's examples, because otherwise tests fail for reasons that are hard to debug later; the budget calculation; and the fallback logic for default assumptions.
- **Skimmed:** most of the rest. By skimming I mean picking out the key points, not reading every line: does the eval include the checks I asked for, is it asking the right questions, and what are the important bullet points in the judge prompt.
- **Shipped without a full read:** the CLI wrapper and the README. They looked right and I merged them, because they are low risk, easy to change and don't affect the agent's logic.

### What I'd do differently next time

- **Think harder about failure handling and edge cases up front.** Most of the problems I hit were failures I wasn't expecting.
- **Test my assumptions instead of just making them.** Several defects came from assumptions nothing checked.
- **Give the eval more time.** I added the hallucination dimension and its judge late and in a rush, and it shows: many of the reported failures are judge verdicts I don't think are valid.

### If this had to run at scale

10,000 requests an hour is about 3 a second, and each request makes several model calls.

- **Model:** Flash-Lite is cheap and good enough for this, so I would mainly move to the newest Flash version; I had to drop to 3.1 because the newer ones were stalling. At this volume I would also consider a self-hosted model that I can tune.
- **Prompting:** I would go through the prompt line by line myself. I agreed with most of it on a rough read, but it was too rigid, which showed when a request had no origin.
- **Schema and search:** picking by description is fast enough for now. If destination and accommodation styles were summarised into tags, a tag filter could be faster and better.
- **Eval:** I started out assuming that an agent that follows instructions isn't hallucinating. That was wrong, so hallucination stays its own dimension. The budget checks held up.

## Summary

I built a single-turn trip idea agent in Python with Pydantic AI on Gemini 3.1 Flash-Lite. One planner agent calls four tools over mock data and returns a plan, a cannot-plan result with questions, or an agent error. The model only picks IDs; code fills in names and prices and computes the budget.

I planned first, had Claude review the plan against the brief, and then built it as small draft PRs that I reviewed and merged one at a time.

The eval runs the brief's seven examples on three dimensions. The first run found real defects: the agent asked for an origin instead of planning without flights, and it invented a stated budget. After the fixes, the second run scored 98% on follow-through, 100% on budget and 82% on hallucination, and every remaining failure was an LLM-judge verdict, most of which I think are wrong.

I went over the two-hour budget. Most of the overrun went to Gemini requests that hung, which led to the 60-second timeout and the switch of model.

The main gaps are the judge, which needs more work than I had time for, and the lack of an overall time limit per plan.
