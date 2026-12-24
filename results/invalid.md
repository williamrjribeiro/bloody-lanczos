# Invalid input checks

Binary: `/workspace/blood-lanczos/bin/blood_lanczos`

38 cases, 0 FAILED

| case | want exit | got | stderr (first line) | result |
| --- | --- | --- | --- | --- |
| no args | 2 | 2 | blood_lanczos: error: expected 2 arguments (an absolute .png path and a factor), got 0 | pass |
| one arg | 2 | 2 | blood_lanczos: error: expected 2 arguments (an absolute .png path and a factor), got 1 | pass |
| three args | 2 | 2 | blood_lanczos: error: expected 2 arguments (an absolute .png path and a factor), got 3 | pass |
| relative path | 2 | 2 | blood_lanczos: error: input path must be absolute (start with '/'): img.png | pass |
| ./ relative path | 2 | 2 | blood_lanczos: error: input path must be absolute (start with '/'): ./img.png | pass |
| factor '1' | 2 | 2 | blood_lanczos: error: invalid factor '1': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '0' | 2 | 2 | blood_lanczos: error: invalid factor '0': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '6' | 2 | 2 | blood_lanczos: error: invalid factor '6': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '-1' | 2 | 2 | blood_lanczos: error: invalid factor '-1': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '+2' | 2 | 2 | blood_lanczos: error: invalid factor '+2': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '02' | 2 | 2 | blood_lanczos: error: invalid factor '02': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '2.0' | 2 | 2 | blood_lanczos: error: invalid factor '2.0': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor 'abc' | 2 | 2 | blood_lanczos: error: invalid factor 'abc': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| factor '' | 2 | 2 | blood_lanczos: error: invalid factor '': must be one of 2, 3, 4, 5, -2, -3, -4, -5 | pass |
| missing file | 1 | 1 | blood_lanczos: error: cannot read /workspace/blood-lanczos/results/tmp/invalid/nope.png: n | pass |
| directory dir.png | 1 | 1 | blood_lanczos: error: cannot read /workspace/blood-lanczos/results/tmp/invalid/dir.png: is | pass |
| empty.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/empty.png: not a PNG fi | pass |
| truncated.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/truncated.png: corrupt  | pass |
| truncated.png (factor -3) | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/truncated.png: corrupt  | pass |
| no_iend.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/no_iend.png: corrupt PN | pass |
| badcrc.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/badcrc.png: corrupt PNG | pass |
| badcrc.png (factor -3) | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/badcrc.png: corrupt PNG | pass |
| badsig.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/badsig.png: not a PNG f | pass |
| sig_only.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/sig_only.png: corrupt P | pass |
| text.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/text.png: not a PNG fil | pass |
| valid_png.txt | 1/2 | 2 | blood_lanczos: error: input path must end in .png: /workspace/blood-lanczos/results/tmp/in | pass |
| jpeg.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/jpeg.png: not a PNG fil | pass |
| testdata/invalid/badcrc.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_badcrc.png: corrupt  | pass |
| testdata/invalid/badsig.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_badsig.png: not a PN | pass |
| testdata/invalid/empty.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_empty.png: not a PNG | pass |
| testdata/invalid/idat_garbage.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_idat_garbage.png: co | pass |
| testdata/invalid/jpeg_named.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_jpeg_named.png: not  | pass |
| testdata/invalid/notpng.txt | 1/2 | 2 | blood_lanczos: error: input path must end in .png: /workspace/blood-lanczos/results/tmp/in | pass |
| testdata/invalid/text.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_text.png: not a PNG  | pass |
| testdata/invalid/truncated.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/td_truncated.png: corru | pass |
| APNG syn_apng.png | 1 | 1 | blood_lanczos: error: /workspace/blood-lanczos/results/tmp/invalid/syn_apng.png: unsupport | pass |
| valid run twice (factor 2) | 0 | 0 |  | pass |
| valid run twice (factor -2) | 0 | 0 |  | pass |
