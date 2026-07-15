class AgentPlatformError(RuntimeError):
    """Base domain/application error."""


class StaleRunError(AgentPlatformError):
    pass


class ThreadStartBusyError(AgentPlatformError):
    pass


class AgentDefinitionNotFoundError(AgentPlatformError):
    pass


class AgentMismatchError(AgentPlatformError):
    pass


class ProtocolConfigurationError(AgentPlatformError):
    pass
