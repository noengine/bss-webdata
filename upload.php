<?php
$uploadDirectory = '/home2/beverle1/test_logs_files';
$message = '';

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!isset($_FILES['file']) || !is_array($_FILES['file'])) {
        $message = 'Please select a file to upload.';
    } else {
        $file = $_FILES['file'];

        if ($file['error'] !== UPLOAD_ERR_OK) {
            $message = 'The upload failed. Please select a file and try again.';
        } elseif (!is_dir($uploadDirectory) || !is_writable($uploadDirectory)) {
            $message = 'The upload directory is missing or is not writable.';
        } else {
            $filename = basename(str_replace('\\', '/', $file['name']));
            $extension = strtolower(pathinfo($filename, PATHINFO_EXTENSION));
            if ($filename === '' || $filename === '.' || $filename === '..') {
                $message = 'The selected file has an invalid filename.';
            } elseif ($extension !== 'zip') {
                $message = 'Only ZIP files can be uploaded.';
            } else {
                $destination = $uploadDirectory . DIRECTORY_SEPARATOR . $filename;

                if (file_exists($destination)) {
                    $message = 'A file with that name already exists.';
                } elseif (move_uploaded_file($file['tmp_name'], $destination)) {
                    $message = 'File uploaded successfully.';
                } else {
                    $message = 'The file could not be saved. Please check the server permissions.';
                }
            }
        }
    }
}

$zipFiles = array();
$listingError = '';

if (!is_dir($uploadDirectory) || !is_readable($uploadDirectory)) {
    $listingError = 'The upload directory is missing or cannot be read.';
} else {
    $entries = scandir($uploadDirectory);

    if ($entries === false) {
        $listingError = 'The files in the upload directory could not be listed.';
    } else {
        foreach ($entries as $entry) {
            $path = $uploadDirectory . DIRECTORY_SEPARATOR . $entry;
            if (is_file($path) && strtolower(pathinfo($entry, PATHINFO_EXTENSION)) === 'zip') {
                $zipFiles[] = $entry;
            }
        }
        sort($zipFiles, SORT_NATURAL | SORT_FLAG_CASE);
    }
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Upload a file</title>
    <style>
        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            padding: 48px 20px;
            background: #f3f6fa;
            color: #233247;
            font: 16px/1.5 Arial, sans-serif;
        }

        main {
            max-width: 680px;
            margin: 0 auto;
            padding: 32px;
            background: #fff;
            border: 1px solid #e1e7ef;
            border-radius: 12px;
            box-shadow: 0 8px 24px rgba(35, 50, 71, 0.08);
        }

        h1, h2 {
            margin-top: 0;
            color: #17365d;
        }

        h2 {
            margin-top: 32px;
            padding-top: 24px;
            border-top: 1px solid #e8edf3;
            font-size: 1.2rem;
        }

        form {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 14px;
            margin-top: 20px;
        }

        label {
            width: 100%;
            font-weight: 600;
        }

        input[type="file"] {
            flex: 1 1 280px;
            min-width: 0;
            padding: 10px;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            background: #fbfcfe;
        }

        button {
            padding: 11px 22px;
            border: 0;
            border-radius: 6px;
            background: #1769aa;
            color: #fff;
            font: inherit;
            font-weight: 600;
            cursor: pointer;
        }

        button:hover {
            background: #125487;
        }

        button:focus-visible, input:focus-visible {
            outline: 3px solid #8cc8f4;
            outline-offset: 2px;
        }

        [role="status"] {
            padding: 12px 14px;
            border-radius: 6px;
            background: #eef5fb;
        }

        ul {
            margin: 0;
            padding: 0;
            list-style: none;
        }

        li {
            overflow-wrap: anywhere;
            padding: 11px 14px;
            border-bottom: 1px solid #e8edf3;
        }

        li::before {
            content: "ZIP";
            display: inline-block;
            margin-right: 12px;
            padding: 2px 6px;
            border-radius: 4px;
            background: #e8f3ec;
            color: #247044;
            font-size: 0.7rem;
            font-weight: 700;
        }

        @media (max-width: 520px) {
            body {
                padding: 20px 12px;
            }

            main {
                padding: 22px 18px;
            }

            button {
                width: 100%;
            }
        }
    </style>
</head>
<body>
    <main>
        <h1>Upload a file</h1>
        <?php if ($message !== ''): ?>
            <p role="status"><?php echo htmlspecialchars($message, ENT_QUOTES, 'UTF-8'); ?></p>
        <?php endif; ?>
        <form method="post" enctype="multipart/form-data">
            <label for="file">Select a ZIP file:</label>
            <input type="file" id="file" name="file" accept=".zip,application/zip" required>
            <button type="submit">upload</button>
        </form>
        <h2>ZIP files in the upload directory</h2>
        <?php if ($listingError !== ''): ?>
            <p role="status"><?php echo htmlspecialchars($listingError, ENT_QUOTES, 'UTF-8'); ?></p>
        <?php elseif (count($zipFiles) === 0): ?>
            <p>No ZIP files found.</p>
        <?php else: ?>
            <ul>
                <?php foreach ($zipFiles as $zipFile): ?>
                    <li><?php echo htmlspecialchars($zipFile, ENT_QUOTES, 'UTF-8'); ?></li>
                <?php endforeach; ?>
            </ul>
        <?php endif; ?>
    </main>
</body>
</html>
