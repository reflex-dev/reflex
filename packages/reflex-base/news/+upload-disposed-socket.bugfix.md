Fix an upload that is answered after the app disposed of its socket, for example because an embedded app was removed from the page. It blocked every later upload with the same id.
