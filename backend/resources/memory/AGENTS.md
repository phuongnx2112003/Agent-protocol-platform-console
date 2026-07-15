# Platform memory

This platform uses a dynamic agent registry. Agent definitions are immutable and versioned.
A running thread remains bound to the agent version selected when the thread starts.
A2A is used for remote agent interoperability. AG-UI transports runtime events to clients.
A2UI carries declarative UI payloads and must never contain executable JavaScript.
