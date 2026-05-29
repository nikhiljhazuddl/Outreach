from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Default pagination that also honours a ?page_size query param."""
    page_size_query_param = "page_size"
    max_page_size = 10000
