An `EnvVar` typed `dict[str, D]` or `Mapping[str, D]`, where `D` is a dataclass, now reads the variables `<NAME>__<KEY>__<FIELD>` into one `D` per lower case key, each value interpreted as the type of its field:

```python
@dataclasses.dataclass
class Client:
    secret: str
    timeout: timedelta = timedelta(seconds=30)


class Env(EnvironmentVariables):
    API_CLIENTS: EnvVar[Mapping[str, Client]] = env_var({})


# API_CLIENTS__POS__SECRET=abc API_CLIENTS__POS__TIMEOUT=5m
Env().API_CLIENTS.get()  # {"pos": Client(secret="abc", timeout=timedelta(minutes=5))}
```
