import unittest
from coopmary.finance import simulate
class FinanceTest(unittest.TestCase):
    def sample(self):
        return dict(statut='test',devise='MAD',investissement_initial=100,tresorerie_initiale=200,charges_fixes_mensuelles={'a':20},services=[dict(nom='service',prix_ht=10,cout_variable_unitaire=5,volume_mensuel=6)],scenarios={'test':1},coefficients_mensuels=[1]*12)
    def test_balance(self):
        m,d,y=simulate(self.sample()); self.assertEqual(len(m),12); self.assertEqual(y[0]['ca_annuel_ht_mad'],720); self.assertEqual(y[0]['solde_exploitation_annuel_mad'],120); self.assertEqual(y[0]['tresorerie_finale_mad'],220); self.assertEqual(y[0]['seuil_ca_mensuel_ht_mad'],40)
    def test_negative_margin(self):
        a=self.sample(); a['services'][0]['cout_variable_unitaire']=15; _,_,y=simulate(a); self.assertIsNone(y[0]['seuil_ca_mensuel_ht_mad']); self.assertGreater(y[0]['besoin_financement_complementaire_mad'],0)
    def test_negative_input(self):
        a=self.sample(); a['investissement_initial']=-1
        with self.assertRaises(ValueError): simulate(a)
if __name__=='__main__': unittest.main()
