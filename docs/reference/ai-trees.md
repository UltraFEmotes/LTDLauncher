# AI trees

Behaviours, scenes and minigames are trees of nodes in `.ainb` files. The SDK reads and writes all 2,572 of the game's trees without changing a byte. There is no visual editor: trees are edited from Python.

```python
from ltdformats.ainbtree import AinbDoc, AinbTree

print(AinbTree(data).describe())      # a readable listing
doc = AinbDoc.parse(data)
doc.set_input(9, "MessageLabel", "MyLabel")
new_data = doc.build()
```

| Function | Does |
| --- | --- |
| `set_input` | Sets a value, or connects another node or a blackboard entry |
| `set_property` | Changes a node's setting |
| `set_plug`, `add_plug`, `remove_plugs` | Changes children and what comes next |
| `add_transition` | Adds a way out, such as `Choice02` |
| `clone_node` | Copies a node, also from another tree |
| `use_query` | Connects a query node, such as a random number |

## Your own version of a tree

```powershell
ltdkit ai tree DemoPR000116
```

This prints a tree with everything in it, and the trees it starts.

Describe your changes in a `.json` file and build it. Nodes are called by the numbers `ai tree` shows, or by the name you give a copy:

```json
{
  "tree": "BePickedUpRoot",
  "from": "BePickedUpRoot",
  "edit": [
    {"do": "copy", "node": 3, "as": "wave", "links": false},
    {"do": "input", "node": "wave", "name": "ASName", "value": "MyMod_Wave"},
    {"do": "branch", "node": 1, "to": "wave", "like": {"node": 1, "n": 0}, "when": 5}
  ]
}
```

```powershell
ltdkit ai build .\ai --mod .\mod-kit\MyMod
```

| `do` | Does |
| --- | --- |
| `input`, `property` | Sets a value of a node |
| `copy` | Copies a node, also from another tree (`uses` and `of`) |
| `link`, `unlink` | Changes or removes links |
| `branch` | One more child. `like` names a child link of the game to copy the kind from, `when` the number that picks it |
| `start` | The tree starts at this node |
| `choice` | One more answer that leads to a node |
| `ask` | An input takes what a query node finds |

The same `tree` and `from` change a tree of the game. Another name in `tree` makes a new one.

{% hint style="warning" %}
The first node of every command carries a mark. Without it the game closes. If you put a node in front, use `set_root`: it moves the mark.
{% endhint %}

## Useful nodes

| Node | Meaning |
| --- | --- |
| `<type 1>` | Picks a child by number. The last child is the default. |
| `<type 3>` | Runs its children together, and ends when all have ended. |
| `RandomS32Query` | A random whole number. `IntMax` is **included**. |
| `ForceSuccessSelector` | Runs its child for `Sec` seconds. |
| `HoldXLinkAndReplaceItemIconDirection` | Shows an item's icon in a balloon above a Mii. |
