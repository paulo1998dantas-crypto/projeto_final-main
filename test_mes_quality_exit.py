import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import erp_service as service
from authz import quality_role
from test_mes_vehicle_entry_deletion import FakeResult


class Connection:
    def __init__(self, entry="AGUARDANDO_O_S", work=None):
        self.entry, self.work = entry, work
        self.event = datetime(2026, 12, 9, tzinfo=timezone.utc)

    def execute(self, statement, params):
        sql = str(statement)
        if 'from erp_work_orders' in sql:
            assert params == {'entry': 'passage-a'}
            return FakeResult([{'status': self.work, 'id': 'os-a'}] if self.work else [])
        assert 'where id=:entry and item_number=:item' in sql
        if params != {'entry': 'passage-a', 'item': 4321}:
            return FakeResult()
        return FakeResult([{'status': self.entry, 'data_chegada': datetime(2026, 12, 8, tzinfo=timezone.utc)}])


class QualityExitTests(unittest.TestCase):
    def test_quality_access_comes_only_from_active_erp_roles(self):
        self.assertEqual(quality_role({"OPERADOR", "APONTAMENTO"}), "operador")
        self.assertEqual(quality_role({"OPERADOR", "APONTAMENTO", "PATIO"}), "patio")
        self.assertEqual(quality_role({"PATIO", "QUALIDADE"}), "qualidade")
        self.assertEqual(quality_role({"ENGENHARIA"}), "engenharia")
        self.assertEqual(quality_role({"ADM"}), "admin")
        self.assertIsNone(quality_role(set()))

    def run_exit(self, conn, status, item=4321):
        return service.close_quality_vehicle_exit(conn, 'passage-a', item, status, 'Qualidade', 'Motivo', conn.event)

    def test_delivery_uses_existing_mes_transition(self):
        conn = Connection('FINALIZADA', 'FINALIZADA')
        with patch.object(service, 'finalize', return_value={'status': 'ENTREGUE'}) as finalize:
            self.assertEqual(self.run_exit(conn, 'ENTREGUE')['status'], 'ENTREGUE')
            finalize.assert_called_once_with(conn, 'os-a', 'Qualidade', notes='Motivo',
                                            target_status='ENTREGUE', event_at=conn.event)

    def test_withdrawal_with_and_without_work_order(self):
        conn = Connection()
        with patch.object(service, 'withdraw_vehicle_entry', return_value={'status': 'RETIRADA'}) as withdraw:
            self.assertEqual(self.run_exit(conn, 'RETIRADA')['status'], 'RETIRADA')
            withdraw.assert_called_once_with(conn, 'passage-a', 'Qualidade', 'Motivo', conn.event)
        conn.work = 'EM_PRODUCAO'
        with patch.object(service, 'finalize', return_value={'status': 'RETIRADA'}) as finalize:
            self.assertEqual(self.run_exit(conn, 'RETIRADA')['status'], 'RETIRADA')
            finalize.assert_called_once_with(conn, 'os-a', 'Qualidade', notes='Motivo',
                                            target_status='RETIRADA', event_at=conn.event)

    def test_never_closes_another_item_or_changes_existing_exit(self):
        with patch.object(service, 'finalize') as finalize:
            with self.assertRaisesRegex(ValueError, 'Item'):
                self.run_exit(Connection('FINALIZADA', 'FINALIZADA'), 'ENTREGUE', item=4322)
            with self.assertRaisesRegex(ValueError, 'finalizada'):
                self.run_exit(Connection(), 'ENTREGUE')
            with self.assertRaisesRegex(ValueError, 'encerramento diferente'):
                self.run_exit(Connection('RETIRADA', 'RETIRADA'), 'ENTREGUE')
            self.assertTrue(self.run_exit(Connection('ENTREGUE', 'ENTREGUE'), 'ENTREGUE')['replayed'])
            finalize.assert_not_called()
