from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_community.utilities import SQLDatabase
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI
import streamlit as st
import os
from sqlalchemy.engine import URL
from sql_safety import execute_readonly, readonly_credentials

st.set_page_config(page_title="Chat with Olist", page_icon=":speech_balloon:")

db = None

MAX_QUESTION_CHARS = 500
MAX_HISTORY_MESSAGES = 12

load_dotenv()


def init_database(user: str, password: str, host: str, database: str) -> SQLDatabase:
    db_uri = URL.create("mysql+mysqlconnector", username=user, password=password,
                        host=host, database=database)
    return SQLDatabase.from_uri(db_uri)


def get_sql_chain(db):
    template = """
    You are a data analyst at a company. You are interacting with a user who is asking you questions about the company's database.
    Based on the table schema below, write a SQL query that would answer the user's question. Take the conversation history into account.
    
    <SCHEMA>{schema}</SCHEMA>
    
    Conversation History: {chat_history}
    
    Write only the SQL query and nothing else. Do not wrap the SQL query in any other text, not even backticks.
    
    Your turn:
    
    Question: {question}
    SQL Query:
    """

    prompt = ChatPromptTemplate.from_template(template)

    llm = ChatOpenAI(model="gpt-3.5-turbo-0125")

    def get_schema(_):
        return db.get_table_info()

    return (
        RunnablePassthrough.assign(schema=get_schema) | prompt | llm | StrOutputParser()
    )


def get_non_db_response(question: str, chat_history: list):
    template = """
    You are an intelligent assistant. A user is asking you a question that might not be related to the database. Provide a helpful response to the user's query.

    Conversation History: {chat_history}

    Question: {question}
    Response:
    """

    prompt = ChatPromptTemplate.from_template(template)
    llm = ChatOpenAI(model="gpt-3.5-turbo-0125")

    chain = (
        RunnablePassthrough.assign(
            question=lambda _: question, chat_history=lambda _: chat_history
        )
        | prompt
        | llm
        | StrOutputParser()
    )

    return chain.invoke(
        {
            "question": question,
            "chat_history": chat_history,
        }
    )


def get_response(user_query: str, db: SQLDatabase, chat_history: list):
    sql_chain = get_sql_chain(db)

    template = """
    You are a data analyst at a company. You are interacting with a user who is asking you questions about the company's database.
    Based on the table schema below, question, sql query, and sql response, write a natural language response.
    <SCHEMA>{schema}</SCHEMA>

    Conversation History: {chat_history}
    SQL Query: <SQL>{query}</SQL>
    User question: {question}
    SQL Response: {response}"""

    prompt = ChatPromptTemplate.from_template(template)

    llm = ChatOpenAI(model="gpt-3.5-turbo-0125")

    chain = (
        RunnablePassthrough.assign(query=sql_chain).assign(
            schema=lambda _: db.get_table_info(),
            response=lambda vars: execute_readonly(db._engine, vars["query"]),
        )
        | prompt
        | llm
        | StrOutputParser()
    )

    try:
        return chain.invoke(
            {
                "question": user_query,
                "chat_history": chat_history,
            }
        )
    except Exception:
        return get_non_db_response(user_query, chat_history)


if "chat_history" not in st.session_state:
    st.session_state.chat_history = [
        AIMessage(
            content="Hello! I'm a SQL assistant. Ask me anything about your database."
        ),
    ]

if not db:
    try:
        readonly_user, readonly_password = readonly_credentials()
    except ValueError:
        st.error("Cần cấu hình tài khoản MySQL chỉ đọc cho tính năng này.")
        st.stop()
    db = init_database(
        user=readonly_user,
        password=readonly_password,
        host=os.getenv("MYSQL_HOST", "mysql"),
        database=os.getenv("MYSQL_DATABASES", "olist"),
    )

st.session_state.db = db

st.title("Chat with Olist")

for message in st.session_state.chat_history:
    if isinstance(message, AIMessage):
        with st.chat_message("AI", avatar="🤖"):
            st.markdown(message.content)
    elif isinstance(message, HumanMessage):
        with st.chat_message("Human", avatar="👩‍🎤"):
            st.markdown(message.content)


user_query = st.chat_input("Type a message...")
if user_query is not None and user_query.strip() != "":
    if len(user_query) > MAX_QUESTION_CHARS:
        st.warning(f"Câu hỏi tối đa {MAX_QUESTION_CHARS} ký tự.")
        st.stop()
    st.session_state.chat_history.append(HumanMessage(content=user_query))
    st.session_state.chat_history = st.session_state.chat_history[-MAX_HISTORY_MESSAGES:]

    with st.chat_message("Human", avatar="👩‍🎤"):
        st.markdown(user_query)
    with st.chat_message("AI", avatar="🤖"):
        response = get_response(
            user_query, st.session_state.db, st.session_state.chat_history
        )
        st.markdown(response)

    st.session_state.chat_history.append(AIMessage(content=response))
