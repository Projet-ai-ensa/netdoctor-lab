from data.schema import FEATURE_COLUMNS, LABEL_COLUMNS, METADATA_COLUMNS


def test_feature_columns_are_unique_and_complete():
    assert len(FEATURE_COLUMNS) == len(set(FEATURE_COLUMNS)) == 20


def test_predictors_exclude_metadata_and_labels():
    banned = set(METADATA_COLUMNS) | set(LABEL_COLUMNS)
    assert not banned & set(FEATURE_COLUMNS)