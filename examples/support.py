import os,sys
from contextlib import suppress
from tracely import Monitor
from apps.provider import refund

def run(mode,monitor):
    def answer(state):
        with monitor.span("retrieval","policy"):
            state["policy"]="Refunds require a confirmed order."
        with suppress(TimeoutError),monitor.span("tool","order"):
            raise TimeoutError
        with monitor.span("llm","model"):
            return refund()[0]

    with monitor.span("workflow","support"):
        if mode=="langchain":
            from langchain_core.runnables import RunnableLambda
            return RunnableLambda(answer).invoke({})
        if mode=="langgraph":
            from langgraph.graph import StateGraph
            graph=StateGraph(dict)
            graph.add_node("support",answer)
            graph.set_entry_point("support")
            graph.set_finish_point("support")
            return graph.compile().invoke({})
        return answer({})

if __name__=="__main__":
    m=Monitor("http://localhost:8000",os.environ["TRACELY_KEY"])
    run(sys.argv[1],m)
    m.close()
    print("Dropped",m.drops)
