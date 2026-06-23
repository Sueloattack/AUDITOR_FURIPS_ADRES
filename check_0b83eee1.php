<?php

$dir = __DIR__ . '/storage/app/private/jobs/0b83eee1/uploads';
if (is_dir($dir)) {
    $files = scandir($dir);
    foreach ($files as $file) {
        if ($file === '.' || $file === '..') continue;
        echo "File: $file, Size: " . filesize("$dir/$file") . " bytes\n";
    }
} else {
    echo "Directory $dir not found\n";
}
