<?php

return [

    // Nothing here is served or uploaded over HTTP: the framework's own
    // routes for the local disk are switched off.
    'disks' => [
        'local' => [
            'driver' => 'local',
            'root' => storage_path('app'),
            'serve' => false,
            'throw' => false,
        ],
    ],

];
