A frontend computed var that raises while hydration builds its state snapshot is left out of that snapshot instead of failing it, so the rest of the page still loads.
