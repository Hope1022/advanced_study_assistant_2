import os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain.chat_models import init_chat_model
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

load_dotenv()
groq_api_key = os.getenv("groq_api_key")
gemini_api_key = os.getenv("GEMINI_API_KEY")
deepseek_api_key = os.getenv("DEEPSEEK_API_KEY")
# class AgentState(TypedDict):
#     question: str
#     history: list[dict]
#     route: str
#     response: str

llm_main = ChatGroq(api_key=groq_api_key,
               model="openai/gpt-oss-20b",
               timeout=15,
               max_retries=1)
backup_1 = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    timeout=15, 
    max_retries=1
)
#backup_1 = init_chat_model("google_genai:gemini-3.5-flash-lite", )
#backup_2 = init_chat_model("deepseek:deepseek-flash",timeout=15, max_retries=1)
backup_2 = ChatOpenAI(
    api_key=os.getenv("OPEN_ROUTER_API_KEY"),
    model="openai/gpt-oss-20b",
    base_url="https://openrouter.ai/api/v1", 
    timeout=15, 
    max_retries=1
    
)
#print(backup_2.invoke("say hi").content)
llm = llm_main.with_fallbacks([backup_1, backup_2])
# llm = ChatOpenAI(
#     model="google/gemma-4-31B-it",
#     api_key=os.getenv("VLLM_API_KEY"),
#     #base_url=os.getenv("VLLM_API"),
#     base_url=os.getenv("VLLM_API").rstrip("/").removesuffix("/chat/completions")
# )

# result = llm.invoke("what is a cell?").content
# print(result)