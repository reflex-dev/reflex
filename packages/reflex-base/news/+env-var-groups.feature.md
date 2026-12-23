An `EnvVar` typed `dict[str, D]` or `Mapping[str, D]`, where `D` is a dataclass, now reads the variables `<NAME>__<KEY>__<FIELD>` into one `D` per lower case key, each value interpreted as the type of its field. With `API_CLIENTS__POS__SECRET=abc` and `API_CLIENTS__POS__TIMEOUT=5m` set:

```python
@dataclasses.dataclass
class Client:
    secret: str
    timeout: timedelta = timedelta(seconds=30)


class Env(EnvironmentVariables):
    API_CLIENTS: EnvVar[Mapping[str, Client]] = env_var({})


Env().API_CLIENTS.get()  # {"pos": Client(secret="abc", timeout=timedelta(minutes=5))}
```
