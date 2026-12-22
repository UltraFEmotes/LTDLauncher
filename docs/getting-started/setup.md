# Set up

1. Install the game with LTDLauncher (**Set Up the Game**). The SDK reads the game files that setup unpacked.
2. Open PowerShell in the folder that holds `sdk-tools`.
3. Make a short name for the tool, for this window:

```powershell
function ltdkit { & .\native-test\upstream\deps\python\python.exe .\sdk-tools\ltdkit.py @args }
```

4. Check that it finds your game:

```powershell
ltdkit text find "tiny island"
```

It should print the file and label of a line from the game. Every page here uses `ltdkit` this way.
