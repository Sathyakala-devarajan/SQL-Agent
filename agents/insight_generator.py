import json
from langchain_core.messages import AIMessage

def insight_generator_agent(state, llm):
    prompt = f"""
You are a business data analyst. Explain the query result in clear, concise English.
Do not invent facts. Use only the SQL, row count, and analysis supplied below.
SQL:
{state.get('sql_query', '')}

Rows returned: {state.get('row_count', 0)}
Analysis:
{state.get('analysis', '')}

Provide:
1. Key observations
2. Important patterns or exceptions
3. One practical business takeaway
"""
    response = llm.invoke(prompt)
    content = response.content if hasattr(response, "content") else str(response)
    print("\n[AGENT 6 - INSIGHT GENERATOR]\n", content)
    message = AIMessage(content=content)
    return {"insights": content, "messages": [message]}
