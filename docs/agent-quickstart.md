# Agent quickstart

Use the CLI from a coding agent with terminal access. FrameClause can also start a local stdio MCP server. MCP reads only files inside the configured workspace and writes new run outputs there. Full Blender rendering is a CLI operation, not an MCP tool.

From the source checkout:

```sh
python -m pip install ".[mcp]"
frameclause mcp --root /absolute/path/to/video-workspace
```

For a client that accepts an stdio server object, configure:

```json
{
  "mcpServers": {
    "frameclause": {
      "command": "frameclause",
      "args": ["mcp", "--root", "/absolute/path/to/video-workspace"]
    }
  }
}
```

If the client cannot find the executable, use its absolute path from the environment where you installed FrameClause. For configuration examples by client, see the [agent workflow](manual.md#put-it-in-an-agent-workflow). The standard MCP client is covered by the test suite; this release does not claim that every host client was tested.

1. **Inspect the render.** Gather shot times and subject regions from the renderer or the contact sheet.
2. **Write the rules.** Identify what should move, what should stay put and what references or sound checks matter.
3. **Check the draft.** Use the JSON result and the exact time range to identify the problem.
4. **Revise and compare.** Keep the original. Compare against the same rules and flag anything measured as a regression or lacking evidence.
5. **Review the output.** Before publishing, watch the final video and run [the release check](manual.md#check-delivery-quality-before-releasing).
