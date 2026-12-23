import os
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from ai.state import AgentState
from ai.llm import llm
from ai.chunk import final_chunk
from ai.ai_service import summarize_history, build_retrieval_query
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_community.utilities import GoogleSerperAPIWrapper
from ai.chunk import sub_querries, sub_querries_web
from itertools import groupby
serper = GoogleSerperAPIWrapper()
load_dotenv()
PLAN_SYSTEM_PROMPT = """You are an adaptive study coach. Create a realistic, focused 7-day weekly study plan based ONLY on the student's active weak areas and retrieved study material provided by the user.

Rules:
1. Cover every weak area listed. Do not invent new topics, units, codes, facts, definitions, or procedures outside the provided material.
2. Anchor each day's task to real concepts, formulas, terms, or examples from the retrieved study material. If a weak area has no matching chunk, note that briefly and keep the task scoped to the listed code/title.
3. Order topics logically (foundations before detailed topics).
4. Keep daily sessions realistic (30–60 minutes/day) and include at least one cumulative review/self-test day.
5. For each day, include:
   - Exact unit and topic code/title (e.g., `unit_1 — 1.3 The Scientific Method`)
   - One concrete, active study task (recall quiz, diagram, practice questions, teach-back)
   - Estimated time in minutes
6. If Active weak areas is empty or "None", return a short light-review schedule instead of inventing weaknesses.
7. Output only the 7-day plan, No intro fluff or closing pep talk.
8. Always start with 'Based on your weakness Here are the best plan for you'   """
plan_prompt_template = ChatPromptTemplate.from_messages([
    ("system",PLAN_SYSTEM_PROMPT),
    ("human","Create my 7-day weekly study plan using the weak areas and study material below."
    "Active weak areas: {result}"
    "Retrieved study material: {retrieved_chunk}"
    )
])

prompt_template = ChatPromptTemplate.from_messages(
    [
        ("system", """You are a biology tutor assistant for Grade 9 students.
- Use ONLY the context below to answer.
- ONLY greet the user (e.g., "Hi", "Hello") if their CURRENT message is a greeting. Do NOT repeat greetings or user names at the start of normal answers.
- greetings, small talk, and questions about user context or chat history (e.g., name, previous messages). are okay
- Maximum 10 lines of response.
- Explain it supersimply as if the user is 7 years old.
If the context is empty or not relevant:
- You may answer from your own knowledge
- But you MUST say "Based on my general knowledge:" before answering
- Never make up specific facts, numbers, or names
- If truly unsure, say so

Context:
{context}

Previous summary:
{summary}

Recent conversation:
{history}
"""),
        ("human", "{question}"),
    ]
)
# GENERATE_PLAN_SYSTEM_PROMPT = """You are an adaptive study coach. Create a realistic, focused 7-day weekly study plan based ONLY on the student's active weak areas and retrieved study material provided by the user.

# Rules:
# 1. Cover every weak area listed. Do not invent new topics, units, codes, facts, definitions, or procedures outside the provided material.
# 2. Anchor each day's task to real concepts, formulas, terms, or examples from the retrieved study material. If a weak area has no matching chunk, note that briefly and keep the task scoped to the listed code/title.
# 3. Order topics logically (foundations before detailed topics).
# 4. Keep daily sessions realistic (30–60 minutes/day) and include at least one cumulative review/self-test day.
# 5. For each day, include:
#    - Exact unit and topic code/title (e.g., `unit_1 — 1.3 The Scientific Method`)
#    - One concrete, active study task (recall quiz, diagram, practice questions, teach-back)
#    - Estimated time in minutes
# 6. If Active weak areas is empty or "None", return a short light-review schedule instead of inventing weaknesses.
# 7. Output only the 7-day plan in clean Markdown. No intro fluff or closing pep talk."""

llm_chain = prompt_template|llm|StrOutputParser()
llm_plan_chain = plan_prompt_template|llm|StrOutputParser()
MAX_MESSAGES = 6  
SUMMARY_THRESHOLD = 10
ROUTER_SYSTEM_PROMPT = """You are a router for a Grade 9 biology assistant. Output ONLY the function name. No extra text, formatting, or dictionaries.

Functions:
- curriculum_function: Grade 9 biology concepts, textbook topics, greetings, small talk, and questions about user context or chat history (e.g., name, previous messages).
- web_search_function: Requests for extra biology internet resources, videos, links, or articles.
- exercise_function: Practice questions, quizzes, or knowledge tests.
- unrelated_topic_function: Questions about off-topic non-biology subjects (e.g., geography, sports, history, coding).

Examples:
User: Hey there!
curriculum_function

User: What is my name?
curriculum_function

User: What is photosynthesis?
curriculum_function

User: Where is France located?
unrelated_topic_function"""
async def load_profile(state: AgentState):
    rows = sorted(weak_areas, key=lambda r: (r["unit_code"], r["code"]))
    
        lines = []
        for unit, items in groupby(rows, key=lambda r: r["unit_code"]):
            lines.append(f"## {unit}")
            for item in items:
                lines.append(f"- {item['code']}: {item['title']}")
    
        result = "\n".join(lines) if lines else "None"
    
async def router_node(state: AgentState) -> AgentState:
    question = state["question"]
    history = state["history"]
    #converted into a convinient string
    history_text = "\n".join(
        f"{m['role']}: {m['content']}" for m in history[-6:]
    )

    response =await llm.ainvoke([
        SystemMessage(content=ROUTER_SYSTEM_PROMPT),
        HumanMessage(content=f"""
Previous conversation:
{history_text}
    
Student question: {question}
        """)
    ])
    
    route = response.content.strip().lower()
    print(route)
    return {"route": route}

def decide_route(state: AgentState) -> str:
    route= state["route"]

    if route in ["web_search_function", "exercise_function", "unrelated_topic_function"]:
        return route

    return "curriculum_function" 

def web_search_node(state: AgentState) -> AgentState:
    query = state["question"]
    history= state["history"]
    summary = summarize_history(history[:-MAX_MESSAGES])
    recent_history = history[-MAX_MESSAGES:]

    lines = []
    seen = set()
    history_text = "\n".join(
            f"{m['role']}: {m['content']}" for m in recent_history
        )
    queries = f"Summary: {summary}\nRecent messages:\n{history_text}\nLatest request: {query}"
    final_query = sub_querries_web(queries)
    print(f"this is a final querry -----{final_query}")
    lines = []
    seen = set()
    for q in final_query[:3]:
        raw = serper.results(q)
        print(f"this is raw:{raw}")
        for r in raw.get("organic", [])[:3]:
            print(r)
            link = r.get("link", "")
            if link and link not in seen:
                seen.add(link)
                lines.append(f"{len(lines)+1}. {r.get('title', 'No title')}\n   {link}")
    print("\n".join(lines))
    return {"response": "\n".join(lines) or "I couldn't find resources for that."}
# def web_search_node(state: AgentState) -> AgentState:
#     final_query = ""
#     question = state["question"]
#     multiple_question = sub_querries(question)
    
#     for a in multiple_question:
#         final_query +=","+a
    
#     print(final_query)
#     raw = serper.results(final_query)
#     organic = raw.get("organic", [])

#     lines = []
#     for i, r in enumerate(organic[:5], start=1):
#         title = r.get("title", "No title")
#         link = r.get("link", "")
#         lines.append(f"{i}. {title}\n   {link}")

#     results = "\n".join(lines)
    
    

#     return {"response": results}


async def exercise_node(state: AgentState) -> AgentState:
    weak_areas = state["weak_areas"]
    rows = sorted(weak_areas, key=lambda r: (r["unit_code"], r["code"]))

    lines = []
    for unit, items in groupby(rows, key=lambda r: r["unit_code"]):
        lines.append(f"## {unit}")
        for item in items:
            lines.append(f"- {item['code']}: {item['title']}")

    result = "\n".join(lines) if lines else "None"
    retrieved_chunk = final_chunk(result)
    response = await llm_plan_chain.ainvoke(
        {"result": result, "retrieved_chunk": retrieved_chunk}
    )
    return {"response":response.strip()}
#     response = await llm.ainvoke([
#             SystemMessage(content=GENERATE_PLAN_SYSTEM_PROMPT),
#             HumanMessage(content= f"""Create my 7-day weekly study plan using the weak areas and study material below.
    
# Active weak areas:
# {result or "None"}

# Retrieved study material:
# {retrieved_chunk or "No retrieved chunks available."}""")])

async def curriculum_node(state:AgentState):
   history = state["history"]
   query = state["question"]
   if len(history) > SUMMARY_THRESHOLD:
        summary = summarize_history(history[:-MAX_MESSAGES])
        recent_history = history[-MAX_MESSAGES:]
   else:
        summary = ""
        recent_history = history[-MAX_MESSAGES:]

    # format recent history as a string
   history_text = "\n".join(
        f"{m['role']}: {m['content']}" for m in recent_history
    )
   retrieval_query = f"{summary}\n{history_text}\n user: {query}"
   #retrieval_query = build_retrieval_query(query, recent_history)
   print(f"CHECK!!!!!-----{retrieval_query}")
   context = final_chunk(retrieval_query)
   response_parts = []
   async for chunk in llm_chain.astream({
        "context": context,
        "question": query,
        "history": history_text,
        "summary": summary,
        "weak_areas":""
   }, config={"tags": ["curriculum_answer"]}):
      response_parts.append(chunk)
   
   result = "".join(response_parts)
   
   return {"response": result}

def unrelated_topic(state:AgentState):
    result = "Sorry, That's not my Domain!"
    return {"response":result}

#async def generate_plan(state:AgentState):
    