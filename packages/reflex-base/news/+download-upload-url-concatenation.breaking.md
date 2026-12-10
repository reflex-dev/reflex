`rx.download` returned from a backend event handler only downloads an upload url built from `rx.get_upload_url(...)` with string concatenation, `+` or an f-string. One built with other operations, such as `.lower()`, is refused with an error in the browser console. Apply the operation to the file name in Python instead:

```python
# Before
return rx.download(url=rx.get_upload_url(name).to(str).lower())
# After
return rx.download(url=rx.get_upload_url(name.lower()))
```
