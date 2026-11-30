"""Safe SQL execution for read-only queries."""

import logging
import re
import asyncio
from typing import Any, List, Dict

from .sql_driver import SqlDriver

logger = logging.getLogger(__name__)

# Regular expression to detect potentially dangerous SQL commands
DANGEROUS_SQL_PATTERN = re.compile(
    r'\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|RENAME|GRANT|REVOKE|MERGE|EXEC|EXECUTE)\b',
    re.IGNORECASE
)


class SafeSqlDriver:
    """SQL driver that only allows read-only queries."""

    def __init__(self, sql_driver: SqlDriver, timeout: int = 30):
        self.sql_driver = sql_driver
        self.timeout = timeout

    async def execute_query(self, query: str, params: Any = None) -> List[Dict[str, Any]]:
        """Execute a query after checking if it's safe.

        params 原样透传给底层驱动（SQL 里的 :name 命名参数）。只读模式下
        list_objects 等工具用命名参数，缺了这个形参会在 SQL 发出前就 TypeError。
        """
        # Check if query is potentially dangerous
        if self._is_dangerous_query(query):
            raise ValueError("This query is not allowed in restricted mode (contains potentially dangerous operations)")

        # Execute with timeout to prevent long-running queries
        try:
            return await asyncio.wait_for(
                self.sql_driver.execute_query(query, params),
                timeout=self.timeout
            )
        except asyncio.TimeoutError:
            raise TimeoutError(f"Query execution timed out after {self.timeout} seconds")

    def _is_dangerous_query(self, query: str) -> bool:
        """Check if a query contains potentially dangerous operations."""
        # Remove comments to avoid false positives
        query_no_comments = re.sub(r'--.*$|/\*.*?\*/', '', query, flags=re.MULTILINE | re.DOTALL)
        # Check for dangerous patterns
        return bool(DANGEROUS_SQL_PATTERN.search(query_no_comments))

    @staticmethod
    async def execute_param_query(
        sql_driver: SqlDriver,
        query_template: str,
        params: List[Any]
    ) -> List[Dict[str, Any]]:
        """Execute a parameterized query safely.

        {} 占位符转成 :p1/:p2 命名参数并通过 params= 传给驱动；STPython 的
        paramstyle 是 named，命名参数 + dict 才是它能绑定的形态。
        """
        query = query_template
        bound: Dict[str, Any] = {}
        for i, param in enumerate(params, 1):
            name = "p%d" % i
            query = query.replace('{}', ':' + name, 1)
            bound[name] = param

        # Execute the parameterized query
        return await sql_driver.execute_query(query, params=bound)