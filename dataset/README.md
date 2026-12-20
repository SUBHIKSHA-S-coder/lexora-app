# Dataset

Put the 2,000-document dataset here:

```
dataset/
├── raw/                 <- unzip doc_dataset_5class_2000_v2.zip and copy the CONTENTS of doc_dataset/ here
│   ├── invoice/{pdf,docx,scanned_image}/
│   ├── contract/ ...  email/ ...  leave/ ...  report/ ...
│   └── labels.csv
├── processed/
│   ├── training_data.csv        (python -m app.ml.prepare_dataset)
│   └── workflow_evaluation.csv  (python -m app.ml.evaluate_workflow)
└── labels.csv           (copy of raw/labels.csv: file, type, sub-type, format, expected decision)
```

`dataset/raw/` is in .gitignore (about 100 MB). Keep it out of GitHub.
The **Run demo** button on the admin dashboard picks random files from `dataset/raw`.
