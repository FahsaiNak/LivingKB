"""F02: source tools receive per-run state through the real threaded ToolNode."""
import json
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import AIMessage
from langgraph.graph import START, END, StateGraph
from langgraph.prebuilt import ToolNode

from agent.state import AgentState
from agent.tools import search_paper, get_field_evidence, get_verified_data_source, lookup_corpus

TOOLS = [search_paper, get_field_evidence, get_verified_data_source, lookup_corpus]


def tool_graph():
    graph = StateGraph(AgentState)
    graph.add_node('tools', ToolNode(TOOLS))
    graph.add_edge(START, 'tools')
    graph.add_edge('tools', END)
    return graph.compile()


def state(name):
    text = f'{name} measurements were recorded daily.'
    record = {'paper': {'doi': name}, 'necessary_evidence': {'Units': [{'quote': text}]},
              'data_access': {'sources': [{'status': 'verified', 'location': {'file': name + '.csv'},
                                           'columns': {}, 'preview': []}]}}
    calls = [{'name': tool.name, 'args': args, 'id': str(i), 'type': 'tool_call'}
             for i, (tool, args) in enumerate(zip(TOOLS, [{'query': name}, {'field': 'Units'}, {}, {}]))]
    return {'paper_text': text, 'screening': record,
            'messages': [AIMessage(content='', tool_calls=calls)]}


def assert_results(result, name):
    output = [json.loads(m.content) for m in result['messages'][1:]]
    assert output[0]['sentences'] == [f'{name} measurements were recorded daily.']
    assert output[1]['Units'][0]['quote'].startswith(name)
    assert output[2]['sources'][0]['file'] == name + '.csv'
    assert output[3]['doi'] == name


def test_actual_tool_node_reads_its_graph_state():
    assert_results(tool_graph().invoke(state('paper-A')), 'paper-A')


def test_concurrent_papers_do_not_share_context():
    graph = tool_graph()
    names = [f'paper-{i}' for i in range(8)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda name: graph.invoke(state(name)), names))
    for result, name in zip(results, names):
        assert_results(result, name)


def test_injected_state_is_hidden_from_the_model_tool_schema():
    for tool in TOOLS:
        assert 'state' not in tool.tool_call_schema.model_json_schema()['properties']
