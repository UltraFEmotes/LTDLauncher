# Minigames

Both of these work in the game:

* **A new version of a minigame:** a copy with its own name, text and tuning.
* **A new minigame:** its own rules, made as a new AI tree. Rock Paper Scissors was built this way.

## A new version

1. Add a row to `RSDB/MinigameParam` with a [row patch](data.md): copy a minigame's row and give it a new `__RowId` and labels.
2. Add the texts to `ProgramMsg/MiiTouch/Minigame/MiiTouchMinigame.msbt`: `<Name>`, `<Name>_StartTalk` and `<Name>_Explanation`.
3. Make the game offer it. Its own list ignores new minigames, so this needs a small [code mod](code.md) that changes the minigame of an invitation.

## New rules

| Add | What it is |
| --- | --- |
| A `MinigameParam` row | `DemoId` is the murmur3 hash of your demo's name |
| A `DemoParam` row | `AinName` names your AI tree |
| An `AinParam` row | the tree's settings |
| `AI/<Demo>.root.ainb` | the rules, inside `Pack/AI.Product.100.pack.zs` |

Trees are edited in Python; see [AI trees](../reference/ai-trees.md). There is no single command for this yet.

## How often Miis invite you

`Parameter/GeneralBalancerParam` holds `MinigameBalancer`, `InvitingBalancer` and `FocusInvitingBalancer`. `CoolingSec` is the wait between invitations; lower it while testing.
