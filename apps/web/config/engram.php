<?php

return [

    /*
    | The engram command, as the words of a command line, and the folder it
    | is run in. From the repository root, `uv run engram` finds the workspace.
    */

    'command' => explode(' ', env('ENGRAM_COMMAND', 'uv run engram')),

    'path' => env('ENGRAM_PATH', base_path('../..')),

    // Seconds to wait for an answer. The first reranked search downloads a 600 MB model.
    'timeout' => (int) env('ENGRAM_TIMEOUT', 600),

];
