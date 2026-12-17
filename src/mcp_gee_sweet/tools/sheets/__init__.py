from .charts import register as _register_charts
from .data import register as _register_data
from .dimensions import register as _register_dimensions
from .formatting import register as _register_formatting
from .tabs import register as _register_tabs
from .validation import register as _register_validation
from .view import register as _register_view


def register(tool):
    _register_data(tool)
    _register_tabs(tool)
    _register_dimensions(tool)
    _register_formatting(tool)
    _register_validation(tool)
    _register_view(tool)
    _register_charts(tool)
