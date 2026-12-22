"""Optional LangGraph-native message snapshot codec; no serialization framework."""
def message_codec(value, walk):
    try:
        from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
    except ImportError:
        raise ValueError("Unsupported workflow input type") from None
    cls=type(value)
    if cls not in (HumanMessage, AIMessage, SystemMessage, ToolMessage):
        raise ValueError("Unsupported native message class")
    # Only known Pydantic model fields and plain nested data. Do not call
    # arbitrary serializers, load class names from data, or accept subclasses.
    fields=value.__dict__
    declared=cls.model_fields
    if set(fields)!=set(declared) or value.__pydantic_extra__ or value.__pydantic_private__:
        raise ValueError("Unsupported native message extras or private state")
    field_set=value.model_fields_set
    if not field_set <= declared.keys() or any(type(k) is not str for k in field_set):
        raise ValueError("Unsupported native message field set")
    copied,canonical=walk(fields)
    # Reconstruct an already typed native message without validation-time
    # transformations; preserve explicit-field metadata and container ordering.
    result=cls.model_construct(_fields_set=set(field_set),**copied)
    if type(result) is not cls or result.__pydantic_extra__ or result.__pydantic_private__:
        raise ValueError("Native message reconstruction unsupported")
    _,roundtrip=walk(result.__dict__)
    if roundtrip!=canonical or result.model_fields_set!=field_set:
        raise ValueError("Native message reconstruction changed fields")
    return result,["native-message-v1",cls.__name__,sorted(field_set),canonical]
